from extract import build_user_content, has_text_layer


def test_text_layer_detection():
    assert not has_text_layer("--- page 1 ---\n\n--- page 2 ---\n")
    assert has_text_layer("--- page 1 ---\n" + "warehouse " * 30)


def test_scanned_pdf_is_sent_as_document_block():
    content = build_user_content("--- page 1 ---\n", "scan.pdf", pdf_bytes=b"%PDF-1.4")
    assert content[0]["type"] == "document"
    assert content[0]["source"]["media_type"] == "application/pdf"


def test_text_pdf_is_sent_as_text():
    content = build_user_content("--- page 1 ---\n" + "warehouse " * 30, "a.pdf", pdf_bytes=b"%PDF-1.4")
    assert content[0]["type"] == "text" and "warehouse" in content[0]["text"]
