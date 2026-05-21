import os


class FileReader:
    """Utility helpers for reading and writing project files."""

    @staticmethod
    def read_txt(file_path):
        """Read a UTF-8 text file."""
        try:
            with open(file_path, "r", encoding="utf-8") as file:
                return file.read()
        except Exception as exc:
            print(f"Failed to read text file: {exc}")
            return ""

    @staticmethod
    def read_pdf(file_path):
        """Read all text from a PDF file."""
        try:
            import fitz
            doc = fitz.open(file_path)
            text = ""
            for page in doc:
                text += page.get_text()
            doc.close()
            return text
        except Exception as exc:
            print(f"Failed to read PDF file: {exc}")
            return ""

    @staticmethod
    def save_txt(file_path, content):
        """Write text content to a file."""
        try:
            os.makedirs(os.path.dirname(file_path), exist_ok=True)
            with open(file_path, "w", encoding="utf-8") as file:
                file.write(content)
            return True
        except Exception as exc:
            print(f"Failed to save file: {exc}")
            return False

    @staticmethod
    def read_documents_folder(folder_path):
        """Read all supported documents from a folder."""
        all_content = ""
        supported_extensions = [".pdf", ".txt"]

        if not os.path.exists(folder_path):
            print(f"Document folder does not exist: {folder_path}")
            return all_content

        for filename in os.listdir(folder_path):
            file_path = os.path.join(folder_path, filename)
            if not os.path.isfile(file_path):
                continue

            ext = os.path.splitext(filename)[1].lower()
            if ext not in supported_extensions:
                continue

            if ext == ".pdf":
                content = FileReader.read_pdf(file_path)
                all_content += f"\n\n=== PDF Document: {filename} ===\n{content}"
            elif ext == ".txt":
                content = FileReader.read_txt(file_path)
                all_content += f"\n\n=== Text File: {filename} ===\n{content}"

        return all_content
