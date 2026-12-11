import ast
import urllib.parse
from pathlib import Path


SOURCE = Path(__file__).parents[1] / "main.py"


def _main_ast():
    return ast.parse(SOURCE.read_text(encoding="utf-8"))


def test_failure_logger_only_receives_label_and_status():
    tree = _main_ast()
    helper = next(
        node for node in tree.body
        if isinstance(node, ast.FunctionDef)
        and node.name == "_log_image_request_failure"
    )

    class Logger:
        def __init__(self):
            self.messages = []

        def error(self, message):
            self.messages.append(message)

    logger = Logger()
    namespace = {"logger": logger}
    exec(compile(ast.Module(body=[helper], type_ignores=[]), str(SOURCE), "exec"), namespace)
    namespace["_log_image_request_failure"]("图片生成失败", 502)

    assert logger.messages == ["图片生成失败，HTTP 状态码: 502"]


def test_both_http_failure_paths_log_only_fixed_label_and_status():
    tree = _main_ast()
    calls = [
        node for node in ast.walk(tree)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id == "_log_image_request_failure"
    ]
    assert len(calls) == 2
    assert all(len(call.args) == 2 for call in calls)
    assert all(isinstance(call.args[0], ast.Constant) for call in calls)
    assert all(
        isinstance(call.args[1], ast.Attribute)
        and call.args[1].attr == "status_code"
        for call in calls
    )

    sensitive = {"url", "e", "text", "content"}
    for node in calls:
        assert not any(
            isinstance(child, ast.Name) and child.id in sensitive
            for child in ast.walk(node)
        )

    plugin = next(node for node in tree.body if isinstance(node, ast.ClassDef)
                  and node.name == "StickerPlugin")
    for method_name in ("start_sticker_session", "handle_session_message"):
        method = next(node for node in plugin.body
                      if isinstance(node, ast.AsyncFunctionDef)
                      and node.name == method_name)
        for call in (n for n in ast.walk(method) if isinstance(n, ast.Call)):
            if (isinstance(call.func, ast.Attribute)
                    and isinstance(call.func.value, ast.Name)
                    and call.func.value.id == "logger"):
                assert not any(
                    isinstance(child, ast.Name) and child.id == "e"
                    for child in ast.walk(call)
                )


def test_sticker_paths_preserve_style_mapping_and_encode_text_offline():
    tree = _main_ast()
    plugin = next(node for node in tree.body if isinstance(node, ast.ClassDef)
                  and node.name == "StickerPlugin")
    method = next(node for node in plugin.body if isinstance(node, ast.FunctionDef)
                  and node.name == "_build_sticker_url")
    method.decorator_list = []
    namespace = {"urllib": urllib}
    exec(compile(ast.Module(body=[method], type_ignores=[]), str(SOURCE), "exec"), namespace)

    build = namespace["_build_sticker_url"]
    owner = type("Plugin", (), {"api_url": "https://api.invalid/generate"})()
    first_style = build(owner, "arcaea", "Hikari", "1", "hello world")
    later_style = build(owner, "arcaea", "Hikari", "2", "hello")
    pjsk_style = build(owner, "pjsk", "Miku", 7, "hello")

    assert "Hikari/hikari.png" in first_style
    assert "Hikari/hikari2.png" in later_style
    assert "Miku/Miku_7.png" in pjsk_style
    assert "key=hello%20world" in first_style
