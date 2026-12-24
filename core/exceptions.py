"""Exceptions métier de PDF & Word Pro.

Principe du rapport (section 7) : erreur technique enregistrée dans le
journal + message simple pour l'utilisateur ; pas de fermeture brutale.
"""


class PDFWordProError(Exception):
    """Erreur de base de l'application."""

    user_message: str = "Une erreur est survenue."

    def __init__(self, message: str = "", user_message: str | None = None):
        super().__init__(message or self.user_message)
        if user_message is not None:
            self.user_message = user_message


class ValidationError(PDFWordProError):
    user_message = "Les paramètres fournis sont invalides."


class FileAccessError(PDFWordProError):
    user_message = "Impossible d'accéder au fichier. Vérifiez le chemin et les droits."


class UnsupportedFormatError(PDFWordProError):
    user_message = "Format de fichier non pris en charge."


class PDFError(PDFWordProError):
    user_message = "Impossible de lire ce document PDF."


class PDFCorruptedError(PDFError):
    user_message = "Ce PDF semble endommagé ou illisible."


class PDFProtectedError(PDFError):
    user_message = "Ce PDF est protégé par un mot de passe."


class PDFEmptyError(PDFError):
    user_message = "Ce PDF ne contient aucune page."


class ConversionError(PDFWordProError):
    user_message = "La conversion a échoué."


class OCRError(PDFWordProError):
    user_message = "La reconnaissance de texte (OCR) a échoué."


class DependencyMissingError(PDFWordProError):
    user_message = "Un composant nécessaire n'est pas installé."


class OutputVerificationError(PDFWordProError):
    user_message = "Le fichier de sortie n'a pas pu être vérifié."


class TaskCancelledError(PDFWordProError):
    user_message = "L'opération a été annulée."
