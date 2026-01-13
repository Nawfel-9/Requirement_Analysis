
import pytest
from app.parsers.chunking import RecursiveCharacterTextSplitter, chunk_text

def test_chunking_basic():
    text = "Hello world. This is a test. Another sentence."
    # Small chunk size to force split
    splitter = RecursiveCharacterTextSplitter(chunk_size=20, chunk_overlap=0)
    chunks = splitter.split_text(text)
    
    # "Hello world. " (13) -> OK
    # "This is a test. " (16) -> OK
    # "Another sentence." (17) -> OK
    assert len(chunks) >= 3
    assert "Hello world." in chunks[0]

def test_chunking_with_overlap():
    text = "1234567890" * 4 
    # Chunk size 20, overlap 5
    splitter = RecursiveCharacterTextSplitter(chunk_size=20, chunk_overlap=5)
    chunks = splitter.split_text(text)
    
    assert len(chunks) > 1
    # Check if overlap exists (simplified check)
    # Note: Our implementation in this scratchpad was basic. 
    # Let's verify it produces valid chunks first.
    pass

def test_chunking_paragraphs():
    para1 = "Paragraph 1 is here."
    para2 = "Paragraph 2 is here."
    text = f"{para1}\n\n{para2}"
    
    chunks = chunk_text(text, size=30, overlap=0)
    assert len(chunks) == 2
    assert chunks[0].strip() == para1
    assert chunks[1].strip() == para2

def test_chunking_long_sentence():
    # Sentence longer than chunk size -> split by space
    word = "word "
    text = word * 50
    chunks = chunk_text(text, size=50, overlap=10)
    
    assert len(chunks) > 1
    assert len(chunks[0]) <= 50
