"""LibreOffice UNO ProtocolHandler for Nodecode Cyber v1."""

from __future__ import annotations

import os
import sys
from typing import Optional, Tuple

# Ensure bundled pythonpath/ is importable when loaded directly by tests or LibreOffice.
_HERE = os.path.dirname(os.path.abspath(__file__))
_PYPATH = os.path.join(_HERE, "pythonpath")
if os.path.isdir(_PYPATH) and _PYPATH not in sys.path:
    sys.path.insert(0, _PYPATH)

import uno
import unohelper
from com.sun.star.awt import XActionListener
from com.sun.star.awt.MessageBoxButtons import BUTTONS_OK
from com.sun.star.awt.MessageBoxType import ERRORBOX, INFOBOX
from com.sun.star.frame import XDispatch, XDispatchProvider
from com.sun.star.lang import XInitialization, XServiceInfo

from nodecode_lo.client import NodecodeClient, NodecodeClientError
from nodecode_lo.config import ConfigError, NodecodeConfig, load_config, save_config
from nodecode_lo.prompts import (
    PromptError,
    build_continue_messages,
    build_edit_messages,
    build_summarize_messages,
    build_translate_messages,
)

IMPL_NAME = "ai.nodecode.libreoffice.ProtocolHandler"
SERVICE_NAMES = ("com.sun.star.frame.ProtocolHandler",)
PROTOCOL_PREFIX = "ai.nodecode.libreoffice:"


def _show_message(ctx, parent_win, title: str, message: str, is_error: bool = False) -> None:
    toolkit = ctx.ServiceManager.createInstanceWithContext("com.sun.star.awt.Toolkit", ctx)
    box_type = ERRORBOX if is_error else INFOBOX
    box = toolkit.createMessageBox(parent_win, box_type, BUTTONS_OK, title, message)
    box.execute()


def _add_control(model, svc: str, name: str, x: int, y: int, w: int, h: int, props: dict):
    ctrl = model.createInstance(svc)
    ctrl.Name = name
    ctrl.PositionX = x
    ctrl.PositionY = y
    ctrl.Width = w
    ctrl.Height = h
    for key, val in props.items():
        setattr(ctrl, key, val)
    model.insertByName(name, ctrl)
    return ctrl


def _prompt_text_dialog(
    ctx,
    parent_win,
    title: str,
    label: str,
    default_value: str = "",
    multiline: bool = False,
) -> Optional[str]:
    smgr = ctx.ServiceManager
    dlg_model = smgr.createInstanceWithContext("com.sun.star.awt.UnoControlDialogModel", ctx)
    dlg_model.Title = title
    dlg_model.Width = 240
    dlg_model.Height = 115 if multiline else 72

    _add_control(
        dlg_model,
        "com.sun.star.awt.UnoControlFixedTextModel",
        "lblPrompt",
        8,
        8,
        224,
        14,
        {"Label": label},
    )
    edit_props = {"Text": default_value}
    if multiline:
        edit_props["MultiLine"] = True
        edit_props["VScroll"] = True
    _add_control(
        dlg_model,
        "com.sun.star.awt.UnoControlEditModel",
        "txtInput",
        8,
        24,
        224,
        58 if multiline else 16,
        edit_props,
    )
    btn_y = 90 if multiline else 48
    _add_control(
        dlg_model,
        "com.sun.star.awt.UnoControlButtonModel",
        "btnOk",
        128,
        btn_y,
        48,
        16,
        {"Label": "Run", "PushButtonType": 1, "DefaultButton": True},
    )
    _add_control(
        dlg_model,
        "com.sun.star.awt.UnoControlButtonModel",
        "btnCancel",
        184,
        btn_y,
        48,
        16,
        {"Label": "Cancel", "PushButtonType": 2},
    )

    dialog = smgr.createInstanceWithContext("com.sun.star.awt.UnoControlDialog", ctx)
    dialog.setModel(dlg_model)
    toolkit = smgr.createInstanceWithContext("com.sun.star.awt.Toolkit", ctx)
    dialog.createPeer(toolkit, parent_win)
    result = dialog.execute()
    text = dialog.getControl("txtInput").getText() if result == 1 else None
    dialog.dispose()
    return text


class _TestConnectionListener(unohelper.Base, XActionListener):
    def __init__(self, dialog):
        self.dialog = dialog

    def actionPerformed(self, event) -> None:
        status_ctrl = self.dialog.getControl("lblStatus")
        try:
            cfg = _read_settings_from_dialog(self.dialog)
            client = NodecodeClient(cfg)
            ok, msg = client.test_connection()
            status_ctrl.setText(msg if ok else f"Error: {msg}")
        except (ConfigError, NodecodeClientError) as exc:
            status_ctrl.setText(f"Error: {exc}")

    def disposing(self, source) -> None:
        pass


def _read_settings_from_dialog(dialog) -> NodecodeConfig:
    return NodecodeConfig(
        base_url=dialog.getControl("txtBaseUrl").getText(),
        api_key=dialog.getControl("txtApiKey").getText(),
        model=dialog.getControl("txtModel").getText(),
        max_tokens=dialog.getControl("txtMaxTokens").getText(),
        temperature=dialog.getControl("txtTemperature").getText(),
        timeout_secs=dialog.getControl("txtTimeout").getText(),
    ).normalized()


def _settings_dialog(ctx, parent_win) -> None:
    cfg = load_config()
    smgr = ctx.ServiceManager
    dlg_model = smgr.createInstanceWithContext("com.sun.star.awt.UnoControlDialogModel", ctx)
    dlg_model.Title = "Nodecode Cyber v1 Settings"
    dlg_model.Width = 270
    dlg_model.Height = 196

    rows = [
        ("Base URL:", "txtBaseUrl", cfg.base_url, {}),
        ("API Key:", "txtApiKey", cfg.api_key, {"EchoChar": ord("*")}),
        ("Model:", "txtModel", cfg.model, {}),
        ("Max Tokens:", "txtMaxTokens", str(cfg.max_tokens), {}),
        ("Temperature:", "txtTemperature", str(cfg.temperature), {}),
        ("Timeout (s):", "txtTimeout", str(cfg.timeout_secs), {}),
    ]
    y = 10
    for idx, (label, name, value, extra) in enumerate(rows):
        _add_control(
            dlg_model,
            "com.sun.star.awt.UnoControlFixedTextModel",
            f"lblRow{idx}",
            8,
            y + 2,
            68,
            14,
            {"Label": label},
        )
        props = {"Text": value}
        props.update(extra)
        _add_control(
            dlg_model,
            "com.sun.star.awt.UnoControlEditModel",
            name,
            80,
            y,
            182,
            15,
            props,
        )
        y += 20

    _add_control(
        dlg_model,
        "com.sun.star.awt.UnoControlFixedTextModel",
        "lblStatus",
        8,
        y + 4,
        254,
        28,
        {
            "Label": "API key stored locally (0600) or read from NODECODE_API_KEY. Endpoint: https://api.nodecode.ai/v1",
            "MultiLine": True,
        },
    )
    btn_y = y + 38
    _add_control(
        dlg_model,
        "com.sun.star.awt.UnoControlButtonModel",
        "btnTest",
        8,
        btn_y,
        78,
        16,
        {"Label": "Test Connection"},
    )
    _add_control(
        dlg_model,
        "com.sun.star.awt.UnoControlButtonModel",
        "btnSave",
        158,
        btn_y,
        48,
        16,
        {"Label": "Save", "PushButtonType": 1, "DefaultButton": True},
    )
    _add_control(
        dlg_model,
        "com.sun.star.awt.UnoControlButtonModel",
        "btnCancel",
        214,
        btn_y,
        48,
        16,
        {"Label": "Cancel", "PushButtonType": 2},
    )

    dialog = smgr.createInstanceWithContext("com.sun.star.awt.UnoControlDialog", ctx)
    dialog.setModel(dlg_model)
    toolkit = smgr.createInstanceWithContext("com.sun.star.awt.Toolkit", ctx)
    dialog.createPeer(toolkit, parent_win)

    listener = _TestConnectionListener(dialog)
    dialog.getControl("btnTest").addActionListener(listener)

    if dialog.execute() == 1:
        try:
            updated = _read_settings_from_dialog(dialog)
            save_config(updated)
            _show_message(ctx, parent_win, "Nodecode", "Settings saved.", is_error=False)
        except (ConfigError, OSError) as exc:
            _show_message(ctx, parent_win, "Nodecode Settings Error", str(exc), is_error=True)
    dialog.dispose()


def _get_writer_selection(doc) -> Tuple[str, object]:
    selection = doc.getCurrentSelection()
    if selection is not None and selection.supportsService("com.sun.star.text.TextRanges"):
        if selection.getCount() > 0:
            text_range = selection.getByIndex(0)
            selected = text_range.getString()
            if selected.strip():
                return selected, text_range
    controller = doc.getCurrentController()
    view_cursor = controller.getViewCursor()
    text_cursor = doc.getText().createTextCursorByRange(view_cursor)
    text_cursor.gotoStartOfParagraph(False)
    text_cursor.gotoEndOfParagraph(True)
    return text_cursor.getString(), text_cursor


def _apply_writer_text(doc, text_range, output: str, mode: str, undo_title: str) -> None:
    undo_mgr = doc.getUndoManager()
    undo_mgr.enterUndoContext(undo_title)
    try:
        if mode == "append":
            existing = text_range.getString()
            sep = "" if (not existing or existing.endswith((" ", "\n", "\t"))) else " "
            text_range.setString(existing + sep + output)
        elif mode == "after_paragraph":
            existing = text_range.getString()
            text_range.setString(existing + "\n\n" + output)
        else:
            text_range.setString(output)
    finally:
        undo_mgr.leaveUndoContext()


def _get_calc_selection(doc) -> Tuple[str, object]:
    selection = doc.getCurrentSelection()
    if selection is None or not hasattr(selection, "getString"):
        raise PromptError("Select a single spreadsheet cell with text first.")
    return selection.getString(), selection


def _apply_calc_text(doc, cell, output: str, mode: str, undo_title: str) -> None:
    undo_mgr = doc.getUndoManager()
    undo_mgr.enterUndoContext(undo_title)
    try:
        if mode == "append":
            existing = cell.getString()
            sep = "" if (not existing or existing.endswith((" ", "\n"))) else " "
            cell.setString(existing + sep + output)
        else:
            cell.setString(output)
    finally:
        undo_mgr.leaveUndoContext()


class NodecodeProtocolHandler(
    unohelper.Base, XServiceInfo, XInitialization, XDispatchProvider, XDispatch
):
    """Handles ai.nodecode.libreoffice:* menu dispatches inside LibreOffice."""

    def __init__(self, ctx):
        self.ctx = ctx
        self.frame = None

    # XInitialization
    def initialize(self, args) -> None:
        if args:
            self.frame = args[0]

    # XServiceInfo
    def getImplementationName(self) -> str:
        return IMPL_NAME

    def supportsService(self, name: str) -> bool:
        return name in SERVICE_NAMES

    def getSupportedServiceNames(self):
        return SERVICE_NAMES

    # XDispatchProvider
    def queryDispatch(self, url, target_frame_name, search_flags):
        if url.Complete.startswith(PROTOCOL_PREFIX):
            return self
        return None

    def queryDispatches(self, requests):
        return tuple(
            self.queryDispatch(req.FeatureURL, req.FrameName, req.SearchFlags)
            for req in requests
        )

    # XDispatch
    def addStatusListener(self, listener, url) -> None:
        pass

    def removeStatusListener(self, listener, url) -> None:
        pass

    def dispatch(self, url, args) -> None:
        command = url.Path
        parent_win = self.frame.getContainerWindow() if self.frame is not None else None
        if command == "Settings":
            _settings_dialog(self.ctx, parent_win)
            return

        doc = self.frame.getController().getModel() if self.frame is not None else None
        if doc is None:
            _show_message(self.ctx, parent_win, "Nodecode", "No active document found.", is_error=True)
            return

        is_writer = doc.supportsService("com.sun.star.text.TextDocument") or doc.supportsService(
            "com.sun.star.text.WebDocument"
        )
        is_calc = doc.supportsService("com.sun.star.sheet.SpreadsheetDocument")
        if not (is_writer or is_calc):
            _show_message(
                self.ctx,
                parent_win,
                "Nodecode",
                "Nodecode currently supports LibreOffice Writer and Calc documents.",
                is_error=True,
            )
            return

        try:
            if is_writer:
                selected, target_obj = _get_writer_selection(doc)
            else:
                selected, target_obj = _get_calc_selection(doc)

            cfg = load_config()
            if command == "Continue":
                messages = build_continue_messages(selected)
                mode, undo_title = "append", "Nodecode: Continue Writing"
            elif command == "EditPrompt":
                instruction = _prompt_text_dialog(
                    self.ctx,
                    parent_win,
                    "Nodecode - Edit with Prompt",
                    "Describe how to rewrite or transform the selected text:",
                    multiline=True,
                )
                if instruction is None:
                    return
                messages = build_edit_messages(selected, instruction)
                mode, undo_title = "replace", "Nodecode: Edit with Prompt"
            elif command == "Summarize":
                messages = build_summarize_messages(selected)
                mode, undo_title = (
                    "after_paragraph" if is_writer else "replace",
                    "Nodecode: Summarize Selection",
                )
            elif command == "Translate":
                lang = _prompt_text_dialog(
                    self.ctx,
                    parent_win,
                    "Nodecode - Translate Selection",
                    "Target language:",
                    default_value=cfg.target_language,
                    multiline=False,
                )
                if lang is None:
                    return
                messages = build_translate_messages(selected, lang)
                mode, undo_title = "replace", f"Nodecode: Translate ({lang})"
            else:
                return

            client = NodecodeClient(cfg)
            output = client.chat_completion(messages)
            if is_writer:
                _apply_writer_text(doc, target_obj, output, mode, undo_title)
            else:
                _apply_calc_text(doc, target_obj, output, mode, undo_title)
        except (PromptError, ConfigError, NodecodeClientError) as exc:
            _show_message(self.ctx, parent_win, "Nodecode Error", str(exc), is_error=True)
        except Exception as exc:  # pragma: no cover - defensive UI guard
            _show_message(
                self.ctx,
                parent_win,
                "Nodecode Error",
                f"Unexpected error: {exc}",
                is_error=True,
            )


g_ImplementationHelper = unohelper.ImplementationHelper()
g_ImplementationHelper.addImplementation(
    NodecodeProtocolHandler,
    IMPL_NAME,
    SERVICE_NAMES,
)
