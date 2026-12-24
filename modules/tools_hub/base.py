"""Éléments communs aux outils du centre d'outils (v2)."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QFileDialog, QFrame, QHBoxLayout, QLabel, QLineEdit,
    QProgressBar, QPushButton, QVBoxLayout, QWidget,
)

from core.task_manager import BackgroundTask
from interface import dialogs

from .lazy import LazyModule

conversion_service = LazyModule("services.conversion_service")


def _out(src: str | None, suffix: str, fallback: str) -> str:
    if src:
        p = Path(src)
        return str(p.with_name(p.stem + suffix))
    return fallback


# ── Widget de barre de progression réutilisable ───────────────────────────────

class _ProgressBar(QWidget):
    """Barre de progression + libellé de statut compact, à insérer dans tout outil."""

    def __init__(self, parent=None):
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 4, 0, 0)
        lay.setSpacing(3)

        self._lbl = QLabel("")
        self._lbl.setObjectName("muted")
        self._lbl.setWordWrap(True)
        self._lbl.setAlignment(Qt.AlignLeft)

        self._bar = QProgressBar()
        self._bar.setRange(0, 100)
        self._bar.setValue(0)
        self._bar.setTextVisible(True)
        self._bar.setFixedHeight(16)

        lay.addWidget(self._lbl)
        lay.addWidget(self._bar)
        self.hide()   # cachée au repos

    def start(self, name: str):
        self._lbl.setText(f"⏳  {name}…")
        self._bar.setValue(0)
        self.show()

    def update(self, percent: int, message: str):
        self._bar.setValue(max(0, min(100, percent)))
        if message:
            self._lbl.setText(message)

    def finish(self, name: str, ok: bool, elapsed: float = 0.0):
        icon = "✅" if ok else "❌"
        dur  = f"  ({int(elapsed)} s)" if elapsed > 0 else ""
        self._lbl.setText(f"{icon}  {name} terminé{dur}")
        self._bar.setValue(100 if ok else 0)
        # Se remet en état repos après 6 secondes
        from PySide6.QtCore import QTimer
        QTimer.singleShot(6000, self.hide)


class _BaseTool(QWidget):
    log_message = Signal(str)
    progress_changed = Signal(int, str)
    open_pdf_requested = Signal(str)
    finished_path = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._task: BackgroundTask | None = None
        self._tasks: list[BackgroundTask] = []
        # Chaque outil dispose d'une barre de progression intégrée.
        # Elle est insérée juste avant le bouton principal par _attach_progress().
        self._progress_widget = _ProgressBar(self)

    def _attach_progress(self, layout: QVBoxLayout):
        """Ajouter la barre de progression dans le layout de l'outil.

        À appeler en fin de __init__ des sous-classes, avant addStretch.
        Exemple :
            self._attach_progress(v)
            v.addStretch(1)
        """
        sep = QFrame()
        sep.setFrameShape(QFrame.HLine)
        sep.setStyleSheet("background: rgba(0,0,0,0.08); border: none; margin: 4px 0;")
        layout.addWidget(sep)
        layout.addWidget(self._progress_widget)

    def _run(self, name: str, fn):
        if self._task is not None and self._task.isRunning():
            dialogs.warn(self, "Opération en cours",
                         "Attendez la fin de l'opération en cours avant de relancer cet outil.")
            return

        def job(progress, check_cancelled):
            return fn(progress, check_cancelled)

        task = BackgroundTask(job, name=name)
        self._task = task
        self._tasks.append(task)
        task.signals.finished.connect(lambda: self._tasks.remove(task) if task in self._tasks else None)
        task.signals.progress.connect(self._on_progress)
        task.signals.error.connect(self._on_task_error)
        task.signals.result.connect(lambda r: self._on_done(name, r))
        task.signals.started.connect(lambda n: (
            self._progress_widget.start(n),
            self.log_message.emit(f"▶ Début : {n}"),
        ))
        task.signals.ended.connect(lambda n, ok, elapsed: (
            self._progress_widget.finish(n, ok, elapsed),
            self.log_message.emit(
                f"{'✅' if ok else '❌'}  {n} terminé en {int(elapsed)} s"
            ),
        ))
        task.start()

    def _on_progress(self, percent: int, message: str):
        self._progress_widget.update(percent, message)
        self.progress_changed.emit(percent, message)
        if message:
            self.log_message.emit(message)

    def _on_task_error(self, user_msg: str, detail: str):
        self.log_message.emit(f"Échec : {user_msg}")
        dialogs.error(self, "Erreur", user_msg, detail or None)

    def shutdown(self, timeout_ms: int = 2000) -> None:
        tasks = list(self._tasks)
        for task in tasks:
            try:
                if task.isRunning():
                    task.request_cancel()
            except Exception:  # noqa: BLE001
                pass
        for task in tasks:
            try:
                if task.isRunning() and not task.wait(timeout_ms):
                    task.terminate()
                    task.wait(500)
            except Exception:  # noqa: BLE001
                pass
        self._tasks.clear()
        self._task = None

    def _on_done(self, name: str, result):
        msg = f"{name} terminé."
        path = None
        if isinstance(result, (str, Path)):
            path = str(result)
            msg = f"{name} terminé : {Path(path).name}"
        elif isinstance(result, list):
            msg = f"{name} terminé : {len(result)} fichier(s) créé(s)."
            if result:
                path = str(result[0])
        elif isinstance(result, conversion_service.ConversionReport):
            path = str(result.output)
            msg = f"{name} terminé : {Path(path).name}"
            if result.warnings:
                msg += "\n\n" + "\n".join(result.warnings)
        self.log_message.emit(msg)
        if path:
            self.finished_path.emit(path)
        dialogs.info(self, name, msg)


class _PickRow(QWidget):
    def __init__(self, label: str, mode: str = "pdf", save: bool = False, placeholder: str = ""):
        super().__init__()
        self.mode = mode
        self.save = save
        h = QHBoxLayout(self); h.setContentsMargins(0, 0, 0, 0)
        self.edit = QLineEdit(); self.edit.setPlaceholderText(placeholder or label)
        btn = QPushButton("Parcourir…"); btn.clicked.connect(self.pick)
        h.addWidget(QLabel(label)); h.addWidget(self.edit, 1); h.addWidget(btn)

    def path(self) -> str:
        return self.edit.text().strip()

    def set_path(self, p: str):
        self.edit.setText(p)

    def pick(self):
        if self.mode == "dir":
            p = dialogs.choose_output_dir(self, "Choisir un dossier")
        elif self.save:
            if self.mode == "pdf":
                p = dialogs.choose_save_pdf(self, "Enregistrer", Path(self.path() or "sortie.pdf").name)
            elif self.mode == "docx":
                p = dialogs.choose_save_docx(self, "Enregistrer", Path(self.path() or "sortie.docx").name)
            else:
                p, _ = QFileDialog.getSaveFileName(self, "Enregistrer", self.path())
        else:
            if self.mode == "pdf":
                p = dialogs.choose_open_pdf(self, "Choisir un PDF")
            elif self.mode == "word":
                p = dialogs.choose_open_word(self, "Choisir un document Word")
            elif self.mode == "images":
                files, _ = QFileDialog.getOpenFileNames(
                    self, "Choisir des images", "",
                    "Images (*.png *.jpg *.jpeg *.webp *.bmp *.tif *.tiff)",
                )
                p = ";".join(files)
            else:
                p, _ = QFileDialog.getOpenFileName(self, "Choisir un fichier")
        if p:
            self.edit.setText(p)
