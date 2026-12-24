"""Tâches en arrière-plan avec progression, chronomètre et annulation.

Nouveautés par rapport à la version initiale
─────────────────────────────────────────────
• TaskSignals émet maintenant `started(str)` et `ended(str, bool, float)` :
  → started(name)                 : nom de la tâche au lancement
  → ended(name, success, elapsed) : nom, succès/échec, durée en secondes
  Cela permet à la barre d'état d'afficher début / fin / durée sans aucun
  couplage entre task_manager et l'interface.

• BackgroundTask.name : libellé de la tâche, transmis dans les signaux.

• start() démarre le chronomètre interne ; run() l'arrête et émet ended().

• Aucune régression : l'API existante (progress, result, error, finished)
  est entièrement préservée.
"""
from __future__ import annotations

import logging
import time
import traceback
from typing import Any, Callable

from PySide6.QtCore import QObject, QThread, Signal

from .exceptions import TaskCancelledError

logger = logging.getLogger(__name__)

# Références fortes vers les tâches en cours.  Un QThread encore vivant ne
# doit jamais être collecté par Python (crash « Destroyed while thread is
# still running »). La tâche est retirée dès qu'elle est réellement terminée.
_RUNNING_TASKS: set["BackgroundTask"] = set()


# ── Signaux ───────────────────────────────────────────────────────────────────

class TaskSignals(QObject):
    # Existants (rétrocompatibles)
    progress  = Signal(int, str)    # pourcentage, message
    result    = Signal(object)      # résultat de la fonction
    error     = Signal(str, str)    # message utilisateur, détail technique
    finished  = Signal()            # toujours émis en dernier

    # Nouveaux — utilisés par StatusBarController
    started   = Signal(str)                 # nom de la tâche
    ended     = Signal(str, bool, float)    # nom, succès, durée secondes


# ── Tâche ─────────────────────────────────────────────────────────────────────

class BackgroundTask(QThread):
    """Exécute ``func(progress_callback, cancel_check, *args, **kwargs)`` dans un thread.

    Paramètres
    ----------
    func      : callable — reçoit (report_progress, check_cancelled, *args, **kwargs)
    name      : libellé affiché dans la barre d'état et les journaux (optionnel)
    *args/**kwargs : transmis à func
    """

    def __init__(self, func: Callable[..., Any], *args, name: str = "", **kwargs):
        super().__init__()
        self.signals        = TaskSignals()
        self._func          = func
        self._args          = args
        self._kwargs        = kwargs
        self._cancel_requested = False
        self._start_time: float | None = None
        self.name: str      = name   # libellé de la tâche

        # Retire la référence une fois le thread réellement arrêté.
        self.finished.connect(lambda: _RUNNING_TASKS.discard(self))

    # ── Démarrage ─────────────────────────────────────────────────────────────

    def start(self, *args, **kwargs) -> None:          # noqa: D102 — Qt API
        _RUNNING_TASKS.add(self)
        self._start_time = time.monotonic()
        if self.name:
            self.signals.started.emit(self.name)
        try:
            super().start(*args, **kwargs)
        except Exception:
            _RUNNING_TASKS.discard(self)
            raise

    # ── Annulation ────────────────────────────────────────────────────────────

    def request_cancel(self) -> None:
        self._cancel_requested = True

    @property
    def cancel_requested(self) -> bool:
        return self._cancel_requested

    def check_cancelled(self) -> None:
        if self._cancel_requested:
            raise TaskCancelledError()

    # ── Progression ───────────────────────────────────────────────────────────

    def report_progress(self, percent: int, message: str = "") -> None:
        self.signals.progress.emit(max(0, min(100, int(percent))), message)

    # ── Exécution ─────────────────────────────────────────────────────────────

    def run(self) -> None:                             # noqa: D102 — Qt API
        success = False
        try:
            result = self._func(self.report_progress, self.check_cancelled,
                                *self._args, **self._kwargs)
            self.signals.result.emit(result)
            success = True
        except TaskCancelledError:
            self.signals.error.emit("L'opération a été annulée.", "")
        except Exception as exc:                       # noqa: BLE001
            user_message = getattr(exc, "user_message", "Une erreur est survenue.")
            detail = f"{exc}\n\n{traceback.format_exc()}"
            logger.error("Tâche en arrière-plan : %s", detail)
            self.signals.error.emit(str(user_message), detail)
        finally:
            elapsed = (
                time.monotonic() - self._start_time
                if self._start_time is not None
                else 0.0
            )
            if self.name:
                self.signals.ended.emit(self.name, success, elapsed)
            self.signals.finished.emit()


# ── Gestionnaire ──────────────────────────────────────────────────────────────

class TaskManager(QObject):
    """Suit les tâches en cours ; permet l'annulation globale."""

    def __init__(self):
        super().__init__()
        self._tasks: list[BackgroundTask] = []

    def start(self, task: BackgroundTask) -> BackgroundTask:
        self._tasks.append(task)
        task.signals.finished.connect(lambda: self._forget(task))
        task.start()
        return task

    def _forget(self, task: BackgroundTask) -> None:
        if task in self._tasks:
            self._tasks.remove(task)

    def cancel_all(self) -> None:
        for task in list(self._tasks):
            task.request_cancel()

    def active_count(self) -> int:
        return len(self._tasks)


# ── Arrêt propre ──────────────────────────────────────────────────────────────

def running_tasks() -> list["BackgroundTask"]:
    """Liste des tâches en cours (copie)."""
    return [t for t in _RUNNING_TASKS if t.isRunning()]


def shutdown_tasks(timeout_ms: int = 4000) -> None:
    """Annule puis attend les tâches en cours avant de quitter l'application.

    Sans cela, fermer la fenêtre pendant un OCR ou un rendu peut détruire un
    QThread encore actif (plantage aléatoire à la fermeture).
    """
    tasks = list(_RUNNING_TASKS)
    if not tasks:
        return
    for task in tasks:
        try:
            task.request_cancel()
        except Exception:                              # noqa: BLE001
            pass
    deadline = time.monotonic() + max(0, timeout_ms) / 1000.0
    for task in tasks:
        try:
            if task.isRunning():
                remaining = max(0, int((deadline - time.monotonic()) * 1000))
                if not task.wait(remaining):
                    logger.warning("Tâche encore active à la fermeture : arrêt forcé.")
                    task.terminate()
                    task.wait(500)
        except Exception:                              # noqa: BLE001
            pass
    _RUNNING_TASKS.clear()
