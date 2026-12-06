"""Prompt builders for LibreOffice Writer and Calc text operations."""

from __future__ import annotations

from typing import Dict, List


class PromptError(ValueError):
    """Raised when required document text or prompt instruction is empty."""


def _clean_text(text: str, label: str) -> str:
    cleaned = (text or "").strip()
    if not cleaned:
        raise PromptError(f"{label} cannot be empty.")
    return cleaned


def build_continue_messages(selection: str) -> List[Dict[str, str]]:
    text = _clean_text(selection, "Selected text")
    return [
        {
            "role": "system",
            "content": (
                "You are a concise writing assistant inside LibreOffice. "
                "Continue the user's text naturally in the same language, tone, and formatting. "
                "Return only the continuation text with no preamble, quotes, or commentary."
            ),
        },
        {
            "role": "user",
            "content": f"Continue the following text seamlessly:\n\n{text}",
        },
    ]


def build_edit_messages(selection: str, instruction: str) -> List[Dict[str, str]]:
    text = _clean_text(selection, "Selected text")
    instr = _clean_text(instruction, "Edit instruction")
    return [
        {
            "role": "system",
            "content": (
                "You are an editor inside LibreOffice. "
                "Apply the user's instruction to the provided text and return only the revised text. "
                "Do not add explanations, markdown code fences, or extra labels unless requested."
            ),
        },
        {
            "role": "user",
            "content": f"Instruction: {instr}\n\nText:\n{text}",
        },
    ]


def build_summarize_messages(selection: str) -> List[Dict[str, str]]:
    text = _clean_text(selection, "Selected text")
    return [
        {
            "role": "system",
            "content": (
                "You summarize documents inside LibreOffice. "
                "Write a clear, concise summary in the same language as the source text. "
                "Return only the summary with no preamble."
            ),
        },
        {
            "role": "user",
            "content": f"Summarize the following text:\n\n{text}",
        },
    ]


def build_translate_messages(selection: str, target_language: str) -> List[Dict[str, str]]:
    text = _clean_text(selection, "Selected text")
    lang = _clean_text(target_language, "Target language")
    return [
        {
            "role": "system",
            "content": (
                "You translate documents inside LibreOffice. "
                "Preserve technical terms, numbers, and structure accurately. "
                "Return only the translated text with no notes or commentary."
            ),
        },
        {
            "role": "user",
            "content": f"Translate the following text into {lang}:\n\n{text}",
        },
    ]
