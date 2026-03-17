from pathlib import Path
from markitdown import MarkItDown


def convert_docx_to_md(docx_path: Path, output_path: Path) -> None:
    md = MarkItDown()
    result = md.convert(str(docx_path))
    output_path.write_text(result.text_content, encoding="utf-8")


if __name__ == "__main__":
    docx_path = Path("outputs/s2/converter_source.docx")
    output_path = Path("outputs/s3/converted.md")
    output_path.parent.mkdir(parents=True, exist_ok=True)
    convert_docx_to_md(docx_path, output_path)
    print(f"Converted markdown: {output_path}")
