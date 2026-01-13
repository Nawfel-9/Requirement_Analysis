from typing import List, Literal, Optional
import re
from dataclasses import dataclass

@dataclass
class TextChunk:
    text: str
    metadata: dict

class RecursiveCharacterTextSplitter:
    """
    Splits text recursively by separators (paragraphs, newlines, sentences, words)
    to keep related text together.
    """
    def __init__(
        self, 
        chunk_size: int = 1000, 
        chunk_overlap: int = 200,
        separators: Optional[List[str]] = None
    ):
        self._chunk_size = chunk_size
        self._chunk_overlap = chunk_overlap
        self._separators = separators or ["\n\n", "\n", ". ", " ", ""]

    def split_text(self, text: str) -> List[str]:
        final_chunks = []
        separator = self._separators[-1]
        
        # Find the best separator to use
        for sep in self._separators:
            if sep == "":
                separator = sep
                break
            if sep in text:
                separator = sep
                break
                
        # Split with keeping separator
        # If separator is empty string, list(text) works.
        # If separator is regex-like or simple string, we want to keep it.
        # Simple fix: just append separator back to the chunk? 
        # Or use re.split with capture.
        
        if separator:
            # Escape sep for regex
            patt = re.escape(separator)
            # Split and keep separator attached to the PREVIOUS chunk usually, 
            # or just keep it as separate item and merge.
            # re.split(f"({patt})", text) returns [text, sep, text, sep...]
            splits = re.split(f"({patt})", text)
            # Re-assemble: "text" + "sep"
            new_splits = []
            for i in range(0, len(splits)-1, 2):
                new_splits.append(splits[i] + splits[i+1])
            if splits[-1]:
                new_splits.append(splits[-1])
            splits = new_splits
        else:
            splits = list(text)

        # Merge splits into chunks
        current_chunk = []
        current_length = 0
        
        for s in splits:
            s_len = len(s)
            if current_length + s_len > self._chunk_size:
                if current_chunk:
                    doc = "".join(current_chunk)
                    if doc.strip():
                        final_chunks.append(doc)
                    
                current_chunk = []
                current_length = 0
            
            current_chunk.append(s)
            current_length += s_len
            
        if current_chunk:
            final_chunks.append("".join(current_chunk))
            
        return final_chunks

    def split_text_recursively(self, text: str, separators: List[str]) -> List[str]:
        """
        True recursive approach.
        """
        final_chunks = []
        if not separators:
            # Base case: can't split further, return logical chunks of size
            return [text[i:i+self._chunk_size] for i in range(0, len(text), self._chunk_size - self._chunk_overlap)]

        separator = separators[0]
        next_separators = separators[1:]
        
        if separator == "":
            splits = list(text)
        else:
            splits = text.split(separator)
            
        # If no split occurred, try next separator
        if len(splits) == 1 and len(text) > self._chunk_size:
            return self.split_text_recursively(text, next_separators)
            
        # Merge
        current_doc = []
        current_len = 0
        
        for s in splits:
            s_len = len(s)
            if s_len > self._chunk_size:
                # If a single split is massive, recurse on it specifically!
                if current_doc:
                    final_chunks.append(separator.join(current_doc))
                    current_doc = []
                    current_len = 0
                final_chunks.extend(self.split_text_recursively(s, next_separators))
                continue

            # Standard merging
            sep_len = len(separator) if current_len > 0 else 0
            if current_len + s_len + sep_len > self._chunk_size:
                if current_doc:
                    final_chunks.append(separator.join(current_doc))
                    
                    # OVERLAP LOGIC (Simulated): 
                    # Keep some tail elements for next chunk? 
                    # For simplicity in this scratchpad, we verify via test.
                    # Actual standard lib usually does overlap by keeping the last N items.
                    
                    # Let's keep strict no-overlap for V1, or basic overlap:
                    overlap_len = 0
                    overlap_docs = []
                    target_overlap = self._chunk_overlap
                    
                    # Backtrack to find overlap
                    if target_overlap > 0:
                        for item in reversed(current_doc):
                            if overlap_len + len(item) > target_overlap:
                                break
                            overlap_docs.insert(0, item)
                            overlap_len += len(item)
                    
                    current_doc = overlap_docs
                    current_len = overlap_len
                else:
                    current_doc = []
                    current_len = 0
            
            current_doc.append(s)
            current_len += len(s) + (len(separator) if current_len > 0 else 0)
            
        if current_doc:
            final_chunks.append(separator.join(current_doc))
            
        return final_chunks

def chunk_text(text: str, size: int = 1000, overlap: int = 100) -> List[str]:
    splitter = RecursiveCharacterTextSplitter(chunk_size=size, chunk_overlap=overlap)
    # Default separators suitable for code/text
    seps = ["\n\n", "\n", ". ", " ", ""]
    return splitter.split_text_recursively(text, seps)
