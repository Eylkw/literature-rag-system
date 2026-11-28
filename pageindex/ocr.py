import importlib.util
import tempfile
from contextlib import contextmanager
from pathlib import Path

import pymupdf


class OCRUnavailableError(RuntimeError):
    pass


OCR_DEPENDENCY_MESSAGE = (
    "检测到图片型 PDF，但当前环境没有可用 OCR 引擎。"
    "请安装 rapidocr 后重试；也可安装 paddleocr 作为备选。"
)


def _module_available(module_name):
    return importlib.util.find_spec(module_name) is not None


def available_ocr_backend():
    if _module_available("rapidocr_onnxruntime") or _module_available("rapidocr"):
        return "rapidocr"
    if _module_available("paddleocr"):
        return "paddleocr"
    return None


def _text_from_rapidocr_result(result):
    if hasattr(result, "txts") and result.txts:
        return "\n".join(str(text) for text in result.txts if text)
    if isinstance(result, tuple):
        result = result[0]
    if not result:
        return ""
    lines = []
    for item in result:
        if isinstance(item, (list, tuple)) and len(item) >= 2:
            lines.append(str(item[1]))
    return "\n".join(line for line in lines if line.strip())


def _text_from_paddleocr_result(result):
    if not result:
        return ""
    lines = []
    for page in result:
        for item in page or []:
            if isinstance(item, (list, tuple)) and len(item) >= 2:
                value = item[1]
                if isinstance(value, (list, tuple)) and value:
                    lines.append(str(value[0]))
    return "\n".join(line for line in lines if line.strip())


def _load_rapidocr_engine():
    try:
        from rapidocr_onnxruntime import RapidOCR
    except ImportError:
        from rapidocr import RapidOCR
    return RapidOCR()


def _load_paddleocr_engine():
    from paddleocr import PaddleOCR

    try:
        return PaddleOCR(use_angle_cls=True, lang="ch", show_log=False)
    except TypeError:
        return PaddleOCR(use_angle_cls=True, lang="ch")


@contextmanager
def _render_pdf_page_images(pdf_path, dpi=180):
    path = Path(pdf_path)
    doc = pymupdf.open(str(path))
    tempdir = tempfile.TemporaryDirectory()
    image_paths = []
    try:
        matrix = pymupdf.Matrix(dpi / 72, dpi / 72)
        for page_index, page in enumerate(doc, 1):
            pix = page.get_pixmap(matrix=matrix, alpha=False)
            image_path = Path(tempdir.name) / f"page-{page_index:04d}.png"
            pix.save(str(image_path))
            image_paths.append((page_index, image_path))
        yield image_paths
    finally:
        doc.close()
        tempdir.cleanup()


def ocr_pdf_page_texts(pdf_path, backend="auto", dpi=180):
    selected_backend = available_ocr_backend() if backend == "auto" else backend
    if selected_backend == "rapidocr":
        engine = _load_rapidocr_engine()
        source = "ocr"
        with _render_pdf_page_images(pdf_path, dpi=dpi) as image_paths:
            return [
                {
                    "page": page_number,
                    "content": _text_from_rapidocr_result(engine(str(image_path))),
                    "source": source,
                    "ocr_backend": selected_backend,
                }
                for page_number, image_path in image_paths
            ]
    if selected_backend == "paddleocr":
        engine = _load_paddleocr_engine()
        source = "ocr"
        with _render_pdf_page_images(pdf_path, dpi=dpi) as image_paths:
            return [
                {
                    "page": page_number,
                    "content": _text_from_paddleocr_result(engine.ocr(str(image_path), cls=True)),
                    "source": source,
                    "ocr_backend": selected_backend,
                }
                for page_number, image_path in image_paths
            ]
    raise OCRUnavailableError(OCR_DEPENDENCY_MESSAGE)
