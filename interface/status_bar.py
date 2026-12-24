"""Barre d'état enrichie — chronomètre, indicateur de tâche, début/fin de traitement.

API publique
────────────
build_status_bar(window) -> StatusBarController

StatusBarController
    .task_started(name)        appeler au début d'un traitement
    .task_progress(pct, msg)   mise à jour pendant le traitement
    .task_finished(name, ok)   appeler à la fin (ok=True → succès, False → erreur)
    .show_message(msg, ms)     message temporaire (compatible QStatusBar.showMessage)
"""
from __future__ import annotations

import time

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QLabel, QProgressBar, QStatusBar


class StatusBarController:
    """Contrôle la barre d'état : chronomètre + ligne début/fin de traitement."""

    def __init__(self, bar: QStatusBar) -> None:
        self._bar = bar
        self._start_time: float | None = None
        self._task_name: str = ""

        # ── Widgets permanents (droite → gauche) ──────────────────────────────

        # Indicateur hors-ligne
        self._offline_lbl = QLabel("● Local / hors ligne")
        self._offline_lbl.setObjectName("muted")

        # Chronomètre
        self._timer_lbl = QLabel("")
        self._timer_lbl.setObjectName("statusTimer")
        self._timer_lbl.setMinimumWidth(80)
        self._timer_lbl.setStyleSheet(
            "font-family: 'Courier New', monospace; font-size: 10pt;"
        )

        # Mini barre de progression inline
        self._progress = QProgressBar()
        self._progress.setFixedWidth(140)
        self._progress.setFixedHeight(14)
        self._progress.setRange(0, 100)
        self._progress.setValue(0)
        self._progress.setTextVisible(False)
        self._progress.hide()

        # Libellé de tâche active
        self._task_lbl = QLabel("")
        self._task_lbl.setObjectName("statusTask")
        self._task_lbl.setMinimumWidth(240)

        # Ajout dans la barre (ordre droite→gauche)
        bar.addPermanentWidget(self._offline_lbl)
        bar.addPermanentWidget(self._timer_lbl)
        bar.addPermanentWidget(self._progress)
        bar.addPermanentWidget(self._task_lbl)

        # Timer Qt pour mettre à jour le chronomètre chaque seconde
        self._qtimer = QTimer()
        self._qtimer.setInterval(500)
        self._qtimer.timeout.connect(self._tick)

        bar.showMessage("Prêt — fonctionnement local")

    # ── API publique ──────────────────────────────────────────────────────────

    def task_started(self, name: str) -> None:
        """À appeler au lancement d'un traitement en arrière-plan."""
        self._task_name = name
        self._start_time = time.monotonic()
        self._progress.setValue(0)
        self._progress.show()
        self._task_lbl.setText(f"⏳  {name}…")
        self._timer_lbl.setText("0 s")
        self._bar.showMessage(f"Début : {name}")
        self._qtimer.start()

    def task_progress(self, percent: int, message: str = "") -> None:
        """Mise à jour de la progression (0-100)."""
        self._progress.setValue(max(0, min(100, percent)))
        if message:
            self._task_lbl.setText(f"⏳  {message}")

    def task_finished(self, name: str, ok: bool = True) -> None:
        """À appeler à la fin du traitement."""
        self._qtimer.stop()
        elapsed = time.monotonic() - self._start_time if self._start_time else 0.0
        self._start_time = None
        self._progress.setValue(100 if ok else 0)

        elapsed_str = _fmt_elapsed(elapsed)
        if ok:
            self._task_lbl.setText(f"✅  {name} — {elapsed_str}")
            self._bar.showMessage(f"Terminé : {name}  ({elapsed_str})", 8000)
        else:
            self._task_lbl.setText(f"❌  {name} — {elapsed_str}")
            self._bar.showMessage(f"Erreur : {name}  ({elapsed_str})", 8000)

        self._timer_lbl.setText(elapsed_str)

        # Masquer la barre de progression après 3 s
        QTimer.singleShot(3000, self._progress.hide)
        # Effacer le libellé de tâche après 10 s
        QTimer.singleShot(10000, lambda: self._task_lbl.setText(""))

    def show_message(self, msg: str, ms: int = 5000) -> None:
        self._bar.showMessage(msg, ms)

    # ── Interne ───────────────────────────────────────────────────────────────

    def _tick(self) -> None:
        if self._start_time is None:
            return
        elapsed = time.monotonic() - self._start_time
        self._timer_lbl.setText(_fmt_elapsed(elapsed))


# ── Helpers ───────────────────────────────────────────────────────────────────

def _fmt_elapsed(seconds: float) -> str:
    s = int(seconds)
    if s < 60:
        return f"{s} s"
    m, s = divmod(s, 60)
    if m < 60:
        return f"{m}m {s:02d}s"
    h, m = divmod(m, 60)
    return f"{h}h {m:02d}m {s:02d}s"


def build_status_bar(window) -> "StatusBarController":
    """Construit et attache la barre d'état enrichie à la fenêtre principale."""
    bar = QStatusBar()
    window.setStatusBar(bar)
    ctrl = StatusBarController(bar)
    # On attache le contrôleur à la fenêtre pour y accéder depuis n'importe où
    window._status_ctrl = ctrl
    return ctrl
