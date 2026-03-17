"""Image Position Extraction from DOCX XML.

Extracts precise position information (x, y, width, height) for images
from Office Open XML (docx) files, including inline and anchored/floating images.
"""

from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional, List
import zipfile
import docx
from docx.document import Document
from lxml import etree

# XML Namespaces
NAMESPACES = {
    "w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main",
    "wp": "http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing",
    "a": "http://schemas.openxmlformats.org/drawingml/2006/main",
    "pic": "http://schemas.openxmlformats.org/drawingml/2006/picture",
    "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
    "rp": "http://schemas.openxmlformats.org/package/2006/relationships",
}

# EMU to other units
EMU_PER_INCH = 914400
POINTS_PER_INCH = 72
PIXELS_PER_INCH = 96  # Default DPI


@dataclass
class ImagePosition:
    """Position information for an image in DOCX.

    Attributes:
        image_id: Unique identifier for the image
        para_index: Paragraph index where image appears
        positioning_type: 'inline' or 'anchor'

        # Position (in EMU - English Metric Units)
        x_offset: Horizontal offset (None for inline)
        y_offset: Vertical offset (None for inline)

        # Size (in EMU)
        width_emu: Image width
        height_emu: Image height

        # Position reference
        relative_from_h: Horizontal reference ('margin', 'page', 'column', 'paragraph')
        relative_from_v: Vertical reference ('margin', 'page', 'column', 'paragraph')

        # Text wrapping
        wrap_type: Text wrapping type (if anchor)

        # Relationship ID for locating the actual image file
        rel_id: Relationship ID to find image in media folder

        # Original XML element path (for debugging)
        xml_xpath: XPath to original element
    """

    image_id: str
    para_index: int
    positioning_type: str  # "inline" or "anchor"

    # Position
    x_offset: Optional[int] = None
    y_offset: Optional[int] = None

    # Size
    width_emu: Optional[int] = None
    height_emu: Optional[int] = None

    # Reference
    relative_from_h: Optional[str] = None
    relative_from_v: Optional[str] = None

    # Wrapping
    wrap_type: Optional[str] = None

    # Image reference
    rel_id: Optional[str] = None

    # Debug
    xml_xpath: Optional[str] = None

    # Computed properties
    @property
    def width_points(self) -> Optional[float]:
        """Width in points (72 points = 1 inch)."""
        if self.width_emu is None:
            return None
        return self.width_emu / EMU_PER_INCH * POINTS_PER_INCH

    @property
    def height_points(self) -> Optional[float]:
        """Height in points."""
        if self.height_emu is None:
            return None
        return self.height_emu / EMU_PER_INCH * POINTS_PER_INCH

    @property
    def width_pixels(self) -> Optional[float]:
        """Width in pixels (at 96 DPI)."""
        if self.width_emu is None:
            return None
        return self.width_emu / EMU_PER_INCH * PIXELS_PER_INCH

    @property
    def height_pixels(self) -> Optional[float]:
        """Height in pixels."""
        if self.height_emu is None:
            return None
        return self.height_emu / EMU_PER_INCH * PIXELS_PER_INCH

    def to_dict(self) -> dict:
        """Convert to dictionary for JSON serialization."""
        return {
            "image_id": self.image_id,
            "para_index": self.para_index,
            "positioning_type": self.positioning_type,
            "position": {
                "x_offset": self.x_offset,
                "y_offset": self.y_offset,
                "relative_from_h": self.relative_from_h,
                "relative_from_v": self.relative_from_v,
            },
            "size": {
                "emu": {"width": self.width_emu, "height": self.height_emu},
                "points": {"width": self.width_points, "height": self.height_points},
                "pixels": {"width": self.width_pixels, "height": self.height_pixels},
            },
            "wrap_type": self.wrap_type,
            "rel_id": self.rel_id,
        }


def emu_to_points(emu: int) -> float:
    """Convert EMU to points.

    Args:
        emu: Value in English Metric Units

    Returns:
        Value in points (72 points = 1 inch)
    """
    return emu / EMU_PER_INCH * POINTS_PER_INCH


def emu_to_pixels(emu: int, dpi: int = 96) -> float:
    """Convert EMU to pixels.

    Args:
        emu: Value in English Metric Units
        dpi: Dots per inch (default 96)

    Returns:
        Value in pixels
    """
    return emu / EMU_PER_INCH * dpi


def _find_wrap_type(anchor: etree._Element) -> Optional[str]:
    """Find text wrapping type from anchor element."""
    # Check for various wrap types
    wrap_types = [
        "wp:wrapNone",
        "wp:wrapSquare",
        "wp:wrapTight",
        "wp:wrapThrough",
        "wp:wrapTopAndBottom",
        "wp:wrapLeft",
        "wp:wrapRight",
        "wp:wrapLargest",
    ]

    for wrap_type in wrap_types:
        parts = wrap_type.split(":")
        element = anchor.find(f".//{parts[0]}:{parts[1]}", NAMESPACES)
        if element is not None:
            return parts[1]

    return None


def _extract_image_from_anchor(
    anchor: etree._Element,
    para_idx: int,
    image_counter: int,
) -> Optional[ImagePosition]:
    """Extract image position from wp:anchor element."""

    # Get position
    pos_h = anchor.find("wp:positionH", NAMESPACES)
    pos_v = anchor.find("wp:positionV", NAMESPACES)
    extent = anchor.find("wp:extent", NAMESPACES)

    x_offset = None
    y_offset = None
    relative_from_h = None
    relative_from_v = None

    # Horizontal position
    if pos_h is not None:
        relative_from_h = pos_h.get("relativeFrom", "page")
        pos_offset_h = pos_h.find("wp:posOffset", NAMESPACES)
        if pos_offset_h is not None and pos_offset_h.text:
            x_offset = int(pos_offset_h.text)

    # Vertical position
    if pos_v is not None:
        relative_from_v = pos_v.get("relativeFrom", "paragraph")
        pos_offset_v = pos_v.find("wp:posOffset", NAMESPACES)
        if pos_offset_v is not None and pos_offset_v.text:
            y_offset = int(pos_offset_v.text)

    # Size
    width_emu = None
    height_emu = None
    if extent is not None:
        width_emu = int(extent.get("cx", 0))
        height_emu = int(extent.get("cy", 0))

    # Find image relationship ID
    rel_id = None
    blip = anchor.find(
        ".//a:graphic/a:graphicData/pic:pic/pic:blipFill/pic:blip", NAMESPACES
    )
    if blip is not None:
        rel_id = blip.get(
            "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}embed"
        )

    # Wrap type
    wrap_type = _find_wrap_type(anchor)

    return ImagePosition(
        image_id=f"img_{image_counter:03d}",
        para_index=para_idx,
        positioning_type="anchor",
        x_offset=x_offset,
        y_offset=y_offset,
        width_emu=width_emu,
        height_emu=height_emu,
        relative_from_h=relative_from_h,
        relative_from_v=relative_from_v,
        wrap_type=wrap_type,
        rel_id=rel_id,
    )


def _extract_image_from_inline(
    inline: etree._Element,
    para_idx: int,
    image_counter: int,
) -> Optional[ImagePosition]:
    """Extract image info from wp:inline element."""

    extent = inline.find("wp:extent", NAMESPACES)

    width_emu = None
    height_emu = None
    if extent is not None:
        width_emu = int(extent.get("cx", 0))
        height_emu = int(extent.get("cy", 0))

    # Find image relationship ID
    rel_id = None
    blip = inline.find(
        ".//a:graphic/a:graphicData/pic:pic/pic:blipFill/pic:blip", NAMESPACES
    )
    if blip is not None:
        rel_id = blip.get(
            "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}embed"
        )

    return ImagePosition(
        image_id=f"img_{image_counter:03d}",
        para_index=para_idx,
        positioning_type="inline",
        width_emu=width_emu,
        height_emu=height_emu,
        rel_id=rel_id,
    )


def find_all_images_with_position(doc_path: Path) -> List[ImagePosition]:
    """Extract all images with position information from a DOCX file.

    This function parses the DOCX XML to find both inline and anchored images,
    extracting their position, size, and wrapping information.

    Args:
        doc_path: Path to the DOCX file

    Returns:
        List of ImagePosition objects, one for each image found
    """
    images: List[ImagePosition] = []
    image_counter = 0

    # Open DOCX as ZIP and read document.xml
    with zipfile.ZipFile(str(doc_path)) as z:
        try:
            doc_xml = z.read("word/document.xml")
        except KeyError:
            # Not a valid DOCX file
            return images

    # Parse XML
    root = etree.fromstring(doc_xml)

    # Find all paragraphs
    paragraphs = root.findall(".//w:p", NAMESPACES)

    for para_idx, para in enumerate(paragraphs):
        # Find all drawing elements in this paragraph
        drawings = para.findall(".//w:drawing", NAMESPACES)

        for drawing in drawings:
            # Check for inline images
            inline = drawing.find("wp:inline", NAMESPACES)
            if inline is not None:
                image_counter += 1
                img_pos = _extract_image_from_inline(inline, para_idx, image_counter)
                if img_pos:
                    img_pos.xml_xpath = f".//w:p[{para_idx + 1}]//wp:inline"
                    images.append(img_pos)
                continue

            # Check for anchored/floating images
            anchor = drawing.find("wp:anchor", NAMESPACES)
            if anchor is not None:
                image_counter += 1
                img_pos = _extract_image_from_anchor(anchor, para_idx, image_counter)
                if img_pos:
                    img_pos.xml_xpath = f".//w:p[{para_idx + 1}]//wp:anchor"
                    images.append(img_pos)

    return images


def get_image_count(doc_path: Path) -> int:
    """Get total count of images in a DOCX file.

    Args:
        doc_path: Path to the DOCX file

    Returns:
        Number of images found
    """
    return len(find_all_images_with_position(doc_path))


# Convenience function for backward compatibility
def find_inline_images(document: Document) -> list:
    """Legacy function - returns basic image info (no position).

    This is kept for backward compatibility with existing code.
    For new code, use find_all_images_with_position() instead.
    """
    from docx2md.inventory.types import RawImageRef

    images = []
    image_counter = 0

    for para_idx, para in enumerate(document.paragraphs):
        for run in para.runs:
            if hasattr(run, "_element"):
                for drawing in run._element.findall(
                    ".//{http://schemas.openxmlformats.org/wordprocessingml/2006/main}drawing"
                ):
                    blips = drawing.findall(
                        ".//{http://schemas.openxmlformats.org/drawingml/2006/main}blip"
                    )

                    if not blips:
                        image_counter += 1
                        text_before = para.text[:50] if para.text else ""
                        text_after = para.text[-50:] if para.text else ""
                        images.append(
                            RawImageRef(
                                image_id=f"img_{image_counter:03d}",
                                source_paragraph_index=para_idx,
                                local_context_before=text_before,
                                local_context_after=text_after,
                                embedded=True,
                                blip_id=None,
                            )
                        )
                        continue

                    for blip in blips:
                        image_id = blip.get(
                            "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}embed"
                        )
                        image_counter += 1

                        text_before = para.text[:50] if para.text else ""
                        text_after = para.text[-50:] if para.text else ""

                        images.append(
                            RawImageRef(
                                image_id=f"img_{image_counter:03d}",
                                source_paragraph_index=para_idx,
                                local_context_before=text_before,
                                local_context_after=text_after,
                                embedded=True,
                                blip_id=image_id,
                            )
                        )

    return images


if __name__ == "__main__":
    # Test
    import sys

    if len(sys.argv) > 1:
        doc_path = Path(sys.argv[1])
        images = find_all_images_with_position(doc_path)

        print(f"Found {len(images)} images:")
        for img in images:
            print(
                f"  - {img.image_id}: {img.positioning_type}, "
                f"size: {img.width_points:.1f}x{img.height_points:.1f} points, "
                f"pos: {img.x_offset}, {img.y_offset}"
            )
