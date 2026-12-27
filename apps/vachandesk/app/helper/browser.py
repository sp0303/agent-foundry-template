"""Walk and submit the app's own server-rendered forms inside a clean WSGI request."""
from dataclasses import dataclass, field
from html.parser import HTMLParser
import io
import threading
from urllib.parse import urlencode, urljoin, urlsplit

from flask import current_app, request
from werkzeug.datastructures import FileStorage, MultiDict
from werkzeug.exceptions import HTTPException
from werkzeug.routing import RequestRedirect
from werkzeug.test import EnvironBuilder

from .. import helper_rules as rules

MAX_TEXT = 6000
MAX_REDIRECTS = 5
SKIP_TAGS = {"script", "style", "svg", "noscript", "template"}
BLOCK_TAGS = {
    "address", "article", "aside", "blockquote", "br", "caption", "dd", "details",
    "div", "dl", "dt", "fieldset", "figcaption", "figure", "footer", "form",
    "h1", "h2", "h3", "h4", "h5", "h6", "header", "hr", "legend", "li", "main",
    "nav", "ol", "p", "pre", "section", "summary", "table", "tbody", "thead",
    "tfoot", "tr", "ul",
}
VOID_TAGS = {
    "area", "base", "br", "col", "embed", "hr", "img", "input", "link",
    "meta", "param", "source", "track", "wbr",
}
TRUE_VALUES = {"1", "true", "yes", "on"}
FALSE_VALUES = {"", "0", "false", "no", "off"}


class Refused(ValueError):
    """Raised when a path, form, field or value is not allowed."""


@dataclass
class Field:
    name: str
    label: str
    type: str
    value: str = ""
    options: list = field(default_factory=list)
    required: bool = False


@dataclass
class Button:
    name: str
    value: str
    label: str

    def __str__(self):
        return self.label


@dataclass
class Form:
    number: int
    path: str
    fields: list = field(default_factory=list)
    buttons: list = field(default_factory=list)
    hidden: list = field(default_factory=list, repr=False)


@dataclass
class Page:
    status: int
    path: str
    title: str
    text: str
    links: list
    forms: list
    heading: str = ""


@dataclass
class Prepared:
    endpoint: str
    method: str
    path: str
    body: list
    title: str
    button: str
    changes: list
    mode: str
    fields: list = field(default_factory=list)
    photo_field: str = ""


def _clean(text):
    return " ".join((text or "").split())


def _safe_path(value):
    if not value or "\\" in value:
        return None
    if any(ord(c) < 32 or ord(c) == 127 for c in value):
        return None
    return value


def _context():
    """Capture everything needed from the active Flask request before leaving its thread."""
    if request.environ.get("app.helper"):
        raise Refused("nested helper request")
    return {
        "wsgi_app": current_app.wsgi_app,
        "url_map": current_app.url_map,
        "cookie": request.headers.get("Cookie", ""),
        "host": request.host,
        "scheme": request.scheme or "http",
        "remote_addr": request.remote_addr or "127.0.0.1",
        "script_root": request.script_root or "",
        "user_agent": request.headers.get("User-Agent", ""),
        "accept_language": request.headers.get("Accept-Language", ""),
    }


def _split_internal(raw, ctx, base_path="/"):
    """Resolve `raw` against `base_path` inside the app. Returns (app_path, full_path) or None.

    `app_path` excludes `script_root` (for url_map matching); `full_path` keeps query string
    and `script_root` (for WSGI PATH_INFO / links).
    """
    raw = _safe_path((raw or "").strip())
    if not raw:
        return None
    if raw.startswith("//"):
        return None
    base_url = f"{ctx['scheme']}://{ctx['host']}{ctx['script_root']}{base_path}"
    joined = urljoin(base_url, raw)
    parts = urlsplit(joined)
    if parts.scheme not in ("http", "https") or parts.netloc != ctx["host"]:
        return None
    path = _safe_path(parts.path)
    if not path or not path.startswith("/"):
        return None
    root = ctx["script_root"]
    if root:
        if path == root:
            route_path = "/"
        elif path.startswith(root + "/"):
            route_path = path[len(root):]
        else:
            return None
    else:
        route_path = path
    query = parts.query
    app_path = f"{route_path}?{query}" if query else route_path
    return app_path, route_path, query


def _match(ctx, app_path, method):
    """Match an app-relative path against url_map. Returns (endpoint, route_path, query) or None."""
    parts = urlsplit(app_path)
    route_path = parts.path or "/"
    query = parts.query
    adapter = ctx["url_map"].bind(ctx["host"], url_scheme=ctx["scheme"])
    try:
        endpoint, _values = adapter.match(route_path, method=method)
    except RequestRedirect as redir:
        target = _split_internal(redir.new_url, ctx, route_path)
        if not target:
            return None
        t_app, t_route, t_query = target
        try:
            endpoint, _values = adapter.match(t_route, method=method)
        except HTTPException:
            return None
        return endpoint, t_route, t_query
    except HTTPException:
        return None
    return endpoint, route_path, query


def _wsgi_call(ctx, method, route_path, query="", body=None, photo=None):
    """Run one request through wsgi_app in a worker thread with a clean context."""
    headers = {"Accept": "text/html,application/xhtml+xml"}
    if ctx["cookie"]:
        headers["Cookie"] = ctx["cookie"]
    if ctx["user_agent"]:
        headers["User-Agent"] = ctx["user_agent"]
    if ctx["accept_language"]:
        headers["Accept-Language"] = ctx["accept_language"]
    if method == "POST":
        headers["Origin"] = f"{ctx['scheme']}://{ctx['host']}"
        headers["Sec-Fetch-Site"] = "same-origin"

    data = None
    content_type = None
    if method == "POST":
        if photo is not None:
            multi = MultiDict(body or [])
            photo_field, photo_value = photo
            multi.add(photo_field, photo_value)
            data = multi
            content_type = "multipart/form-data"
        else:
            data = urlencode(body or []).encode("utf-8")
            content_type = "application/x-www-form-urlencoded"

    full_path = f"{ctx['script_root']}{route_path}" if ctx["script_root"] else route_path
    builder = EnvironBuilder(
        method=method,
        path=full_path,
        query_string=query,
        base_url=f"{ctx['scheme']}://{ctx['host']}",
        data=data,
        content_type=content_type,
        headers=headers,
        environ_overrides={
            "REMOTE_ADDR": ctx["remote_addr"],
            "app.helper": True,
        },
    )
    environ = builder.get_environ()
    outcome = {}

    def run():
        chunks = []
        status_holder = [500]
        headers_holder = [[]]

        def start_response(status, resp_headers, exc_info=None):
            status_holder[0] = int(status.split(" ", 1)[0])
            headers_holder[0] = list(resp_headers)

        result = None
        try:
            result = ctx["wsgi_app"](environ, start_response)
            for chunk in result:
                chunks.append(chunk)
            outcome["status"] = status_holder[0]
            outcome["headers"] = headers_holder[0]
            outcome["body"] = b"".join(chunks)
        except BaseException as exc:  # pragma: no cover - surfaced to caller
            outcome["error"] = exc
        finally:
            if result is not None and hasattr(result, "close"):
                result.close()

    worker = threading.Thread(target=run, daemon=True)
    worker.start()
    worker.join()
    if "error" in outcome:
        raise outcome["error"]
    return outcome["status"], outcome["headers"], outcome["body"]


def _header(headers, name):
    target = name.lower()
    for key, value in headers:
        if key.lower() == target:
            return value
    return ""


class _Parser(HTMLParser):
    def __init__(self, current_path, ctx):
        super().__init__(convert_charrefs=True)
        self.current_path = current_path
        self.ctx = ctx
        self.skip_depth = 0
        self.in_title = False
        self.title_parts = []
        self.h1_depth = 0
        self.h1_parts = []
        self.h1_text = ""
        self.main_depth = 0
        self.body_depth = 0
        self.has_main = False
        self.in_pre = 0
        self.in_row = False
        self.row_cells = 0

        self.main_lines = []
        self.body_lines = []
        self.main_links = []
        self.body_links = []

        self.cur_link = None
        self.labels_by_for = {}
        self.cur_label = None
        self.fieldset_stack = []
        self.cur_legend = None

        self.cur_form = None
        self.raw_forms = []
        self.cur_select = None
        self.cur_option = None
        self.cur_textarea = None
        self.cur_button = None

        self.error_nodes = []
        self.error_depth = 0
        self.error_parts = []

    def _in_content(self):
        return self.main_depth > 0

    def _target_lines(self):
        return self.main_lines if self.main_depth > 0 else self.body_lines

    def _newline(self):
        if self.main_depth > 0:
            if self.main_lines and self.main_lines[-1] != "\n":
                self.main_lines.append("\n")
        if self.body_depth > 0:
            if self.body_lines and self.body_lines[-1] != "\n":
                self.body_lines.append("\n")

    def _push_text(self, text):
        if self.main_depth > 0:
            self.main_lines.append(text)
        if self.body_depth > 0:
            self.body_lines.append(text)

    def _append_control(self, info):
        if self.cur_form is not None:
            self.cur_form["controls"].append(info)

    def _add_error_class(self, attrs_dict):
        classes = set((attrs_dict.get("class") or "").split())
        role = (attrs_dict.get("role") or "").lower()
        return (
            "field-error" in classes
            or "banner--error" in classes
            or role == "alert"
        )

    def handle_starttag(self, tag, attrs):
        tag = tag.lower()
        ad = {k.lower(): ("" if v is None else v) for k, v in attrs}

        if tag in SKIP_TAGS:
            self.skip_depth += 1
            return
        if self.skip_depth > 0:
            return

        if tag == "title":
            self.in_title = True
            return

        if self.h1_depth > 0:
            if tag not in VOID_TAGS:
                self.h1_depth += 1
        elif tag == "h1" and not self.h1_text:
            self.h1_depth = 1
            self.h1_parts = []

        if self.cur_label is not None:
            classes = set((ad.get("class") or "").split())
            if self.cur_label["skip_depth"] > 0:
                if tag not in VOID_TAGS:
                    self.cur_label["skip_depth"] += 1
            elif (
                tag in ("select", "textarea", "option", "button", "small")
                or classes & {"hint", "quiet", "help", "field-error", "for", "small-print"}
            ):
                if tag not in VOID_TAGS:
                    self.cur_label["skip_depth"] = 1

        if tag == "main":
            self.has_main = True
            self.main_depth += 1

        if tag == "body":
            self.body_depth += 1

        if self.error_depth > 0:
            if tag not in VOID_TAGS:
                self.error_depth += 1
            if tag in BLOCK_TAGS:
                self.error_parts.append("\n")
        elif self._add_error_class(ad):
            if tag not in VOID_TAGS:
                self.error_depth = 1
                self.error_parts = []

        if tag in BLOCK_TAGS:
            if tag == "tr":
                self.in_row = True
                self.row_cells = 0
            self._newline()
        elif tag in ("td", "th") and self.in_row:
            if self.row_cells > 0:
                self._push_text(" | ")
            self.row_cells += 1

        if tag == "pre":
            self.in_pre += 1

        if tag == "a" and "href" in ad and self.cur_link is None:
            self.cur_link = {"href": ad["href"], "parts": [], "in_main": self.main_depth > 0}

        if tag == "fieldset":
            self.fieldset_stack.append({"legend": ""})
        elif tag == "legend" and self.fieldset_stack:
            self.cur_legend = []

        if tag == "label":
            self.cur_label = {"for": ad.get("for", ""), "parts": [], "skip_depth": 0}

        if tag == "form":
            method = (ad.get("method") or "get").lower()
            action = ad.get("action")
            self.cur_form = {
                "method": method,
                "action": action,
                "controls": [],
                "buttons": [],
                "hidden": [],
                "in_main": self.main_depth > 0,
            }
            return

        if self.cur_form is not None:
            if tag == "input":
                itype = (ad.get("type") or "text").lower()
                name = ad.get("name", "")
                if not name:
                    return
                if itype == "hidden":
                    self.cur_form["hidden"].append((name, ad.get("value", "")))
                elif itype in ("submit", "image"):
                    label = _clean(ad.get("value", "")) or name
                    self.cur_form["buttons"].append(Button(name, ad.get("value", ""), label))
                elif itype in ("button", "reset"):
                    return
                else:
                    wrap_label = _clean("".join(self.cur_label["parts"])) if self.cur_label else ""
                    self._append_control({
                        "kind": "input",
                        "type": itype,
                        "name": name,
                        "id": ad.get("id", ""),
                        "value": ad.get("value", ""),
                        "checked": "checked" in ad,
                        "required": "required" in ad,
                        "aria_label": _clean(ad.get("aria-label", "")),
                        "fieldset_legend": self.fieldset_stack[-1]["legend"] if self.fieldset_stack else "",
                        "wrap_label_obj": self.cur_label,
                        "wrap_label_prefix": wrap_label,
                    })
            elif tag == "select":
                name = ad.get("name", "")
                if not name:
                    return
                self.cur_select = {
                    "kind": "select",
                    "type": "select",
                    "name": name,
                    "id": ad.get("id", ""),
                    "required": "required" in ad,
                    "aria_label": _clean(ad.get("aria-label", "")),
                    "fieldset_legend": self.fieldset_stack[-1]["legend"] if self.fieldset_stack else "",
                    "wrap_label_obj": self.cur_label,
                    "options": [],
                }
            elif tag == "option" and self.cur_select is not None:
                self.cur_option = {
                    "value": ad.get("value"),
                    "selected": "selected" in ad,
                    "parts": [],
                }
            elif tag == "textarea":
                name = ad.get("name", "")
                if not name:
                    return
                self.cur_textarea = {
                    "kind": "textarea",
                    "type": "textarea",
                    "name": name,
                    "id": ad.get("id", ""),
                    "required": "required" in ad,
                    "aria_label": _clean(ad.get("aria-label", "")),
                    "fieldset_legend": self.fieldset_stack[-1]["legend"] if self.fieldset_stack else "",
                    "wrap_label_obj": self.cur_label,
                    "parts": [],
                }
            elif tag == "button":
                btype = (ad.get("type") or "submit").lower()
                if btype == "submit":
                    self.cur_button = {
                        "name": ad.get("name", ""),
                        "value": ad.get("value", ""),
                        "parts": [],
                    }

    def handle_endtag(self, tag):
        tag = tag.lower()
        if tag in SKIP_TAGS:
            if self.skip_depth > 0:
                self.skip_depth -= 1
            return
        if self.skip_depth > 0:
            return

        if tag == "title":
            self.in_title = False
            return

        if self.h1_depth > 0:
            self.h1_depth -= 1
            if self.h1_depth == 0:
                self.h1_text = _clean("".join(self.h1_parts))
                self.h1_parts = []

        if tag == "option" and self.cur_option is not None and self.cur_select is not None:
            label = _clean("".join(self.cur_option["parts"]))
            val = label if self.cur_option["value"] is None else self.cur_option["value"]
            self.cur_select["options"].append((val, label, self.cur_option["selected"]))
            self.cur_option = None
        elif tag == "select" and self.cur_select is not None:
            self._append_control(self.cur_select)
            self.cur_select = None
        elif tag == "textarea" and self.cur_textarea is not None:
            self.cur_textarea["value"] = "".join(self.cur_textarea["parts"])
            self._append_control(self.cur_textarea)
            self.cur_textarea = None
        elif tag == "button" and self.cur_button is not None:
            label = _clean("".join(self.cur_button["parts"])) or self.cur_button["value"]
            if self.cur_form is not None:
                self.cur_form["buttons"].append(
                    Button(self.cur_button["name"], self.cur_button["value"], label)
                )
            self.cur_button = None
        elif tag == "form" and self.cur_form is not None:
            self.raw_forms.append(self.cur_form)
            self.cur_form = None

        if tag == "label" and self.cur_label is not None:
            label_text = _clean("".join(self.cur_label["parts"]))
            self.cur_label["final"] = label_text
            if self.cur_label["for"] and label_text:
                self.labels_by_for[self.cur_label["for"]] = label_text
            self.cur_label = None
        elif self.cur_label is not None and self.cur_label["skip_depth"] > 0 and tag not in VOID_TAGS:
            self.cur_label["skip_depth"] -= 1

        if tag == "legend" and self.cur_legend is not None:
            if self.fieldset_stack:
                self.fieldset_stack[-1]["legend"] = _clean("".join(self.cur_legend))
            self.cur_legend = None
        elif tag == "fieldset" and self.fieldset_stack:
            self.fieldset_stack.pop()

        if tag == "a" and self.cur_link is not None:
            link_text = _clean("".join(self.cur_link["parts"]))
            target = _split_internal(self.cur_link["href"], self.ctx, self.current_path)
            if link_text and target:
                app_path = target[0]
                if self.cur_link["in_main"]:
                    self.main_links.append((link_text, app_path))
                self.body_links.append((link_text, app_path))
            self.cur_link = None

        if tag == "pre" and self.in_pre > 0:
            self.in_pre -= 1

        if tag in BLOCK_TAGS:
            if tag == "tr":
                self.in_row = False
            self._newline()

        if self.error_depth > 0:
            if tag in BLOCK_TAGS:
                self.error_parts.append("\n")
            self.error_depth -= 1
            if self.error_depth == 0:
                text = _clean("".join(self.error_parts))
                if text:
                    self.error_nodes.append(text)
                self.error_parts = []

        if tag == "main" and self.main_depth > 0:
            self.main_depth -= 1
        if tag == "body" and self.body_depth > 0:
            self.body_depth -= 1

    def handle_data(self, data):
        if self.skip_depth > 0:
            return
        if self.in_title:
            self.title_parts.append(data)
            return
        if self.h1_depth > 0:
            self.h1_parts.append(data)
        if self.cur_textarea is not None:
            self.cur_textarea["parts"].append(data)
        if self.cur_option is not None:
            self.cur_option["parts"].append(data)
        if self.cur_button is not None:
            self.cur_button["parts"].append(data)
        if self.cur_label is not None and self.cur_label["skip_depth"] == 0:
            self.cur_label["parts"].append(data)
        if self.cur_legend is not None:
            self.cur_legend.append(data)
        if self.cur_link is not None:
            self.cur_link["parts"].append(data)
        if self.error_depth > 0:
            self.error_parts.append(data)

        if self.main_depth > 0 or self.body_depth > 0:
            if self.in_pre > 0:
                self._push_text(data)
            else:
                self._push_text(data)

    def _finish_text(self, chunks):
        joined = "".join(chunks)
        lines = []
        for raw in joined.splitlines():
            cleaned = _clean(raw)
            if cleaned:
                lines.append(cleaned)
        text = "\n".join(lines)
        return text[:MAX_TEXT]

    def _label_for(self, ctrl):
        if ctrl.get("id") and ctrl["id"] in self.labels_by_for:
            return self.labels_by_for[ctrl["id"]]
        wrap = ctrl.get("wrap_label_obj")
        if wrap and wrap.get("final"):
            return wrap["final"]
        if ctrl.get("aria_label"):
            return ctrl["aria_label"]
        if ctrl.get("fieldset_legend"):
            return ctrl["fieldset_legend"]
        return ctrl["name"]

    def _build_fields(self, raw_controls):
        fields = []
        radios = {}
        for ctrl in raw_controls:
            ctype = ctrl["type"]
            if ctype == "radio":
                name = ctrl["name"]
                opt_label = self._label_for(ctrl)
                if name not in radios:
                    group_label = ctrl.get("aria_label") or ctrl.get("fieldset_legend") or name
                    entry = Field(
                        name=name,
                        label=group_label,
                        type="radio",
                        value="",
                        options=[],
                        required=ctrl["required"],
                    )
                    radios[name] = entry
                    fields.append(entry)
                else:
                    if ctrl["required"]:
                        radios[name].required = True
                radios[name].options.append((ctrl["value"], opt_label))
                if ctrl["checked"]:
                    radios[name].value = ctrl["value"]
            elif ctype == "checkbox":
                raw_val = ctrl["value"] or "on"
                fields.append(Field(
                    name=ctrl["name"],
                    label=self._label_for(ctrl),
                    type="checkbox",
                    value=raw_val if ctrl["checked"] else "",
                    options=[(raw_val, "yes"), ("", "no")],
                    required=ctrl["required"],
                ))
            elif ctype == "select":
                opts = [(v, lbl) for v, lbl, _sel in ctrl["options"]]
                chosen = next((v for v, _lbl, sel in ctrl["options"] if sel), None)
                if chosen is None and opts:
                    chosen = opts[0][0]
                fields.append(Field(
                    name=ctrl["name"],
                    label=self._label_for(ctrl),
                    type="select",
                    value=chosen or "",
                    options=opts,
                    required=ctrl["required"],
                ))
            elif ctype == "textarea":
                fields.append(Field(
                    name=ctrl["name"],
                    label=self._label_for(ctrl),
                    type="textarea",
                    value=ctrl["value"],
                    options=[],
                    required=ctrl["required"],
                ))
            else:
                fields.append(Field(
                    name=ctrl["name"],
                    label=self._label_for(ctrl),
                    type=ctype,
                    value=ctrl["value"],
                    options=[],
                    required=ctrl["required"],
                ))
        return fields

    def result(self, status):
        title = _clean("".join(self.title_parts))
        use_main = self.has_main
        text = self._finish_text(self.main_lines if use_main else self.body_lines)
        raw_links = self.main_links if use_main else self.body_links
        links = []
        seen = set()
        for link_text, app_path in raw_links:
            if (link_text, app_path) in seen:
                continue
            matched = _match(self.ctx, app_path, "GET")
            if matched and matched[0] in rules.PAGES:
                seen.add((link_text, app_path))
                links.append((link_text, app_path))

        forms = []
        number = 0
        for raw_form in self.raw_forms:
            if use_main and not raw_form["in_main"]:
                continue
            if raw_form["method"] != "post":
                continue
            action = raw_form["action"]
            if action:
                target = _split_internal(action, self.ctx, self.current_path)
                if not target:
                    continue
                action_path = target[0]
            else:
                action_path = urlsplit(self.current_path).path or "/"
            matched = _match(self.ctx, action_path, "POST")
            if not matched or matched[0] not in rules.ACTIONS:
                continue
            number += 1
            forms.append(Form(
                number=number,
                path=action_path,
                fields=self._build_fields(raw_form["controls"]),
                buttons=list(raw_form["buttons"]),
                hidden=list(raw_form["hidden"]),
            ))

        errors = []
        seen_err = set()
        for err in self.error_nodes:
            if err not in seen_err:
                seen_err.add(err)
                errors.append(err)

        return Page(
            status=status,
            path=self.current_path,
            title=title,
            text=text,
            links=links,
            forms=forms,
            heading=self.h1_text,
        ), errors


def _decode(body, headers):
    ctype = _header(headers, "Content-Type")
    charset = "utf-8"
    if "charset=" in ctype.lower():
        charset = ctype.split("charset=", 1)[1].split(";", 1)[0].strip().strip('"')
    try:
        return body.decode(charset, errors="replace")
    except LookupError:
        return body.decode("utf-8", errors="replace")


def _parse_html(html, current_path, status, ctx):
    parser = _Parser(current_path, ctx)
    parser.feed(html)
    parser.close()
    return parser.result(status)


def _open(ctx, path):
    current = path
    for _ in range(MAX_REDIRECTS + 1):
        target = _split_internal(current, ctx, "/")
        if not target:
            raise Refused(f"path not allowed: {path}")
        app_path = target[0]
        matched = _match(ctx, app_path, "GET")
        if not matched or matched[0] not in rules.PAGES:
            raise Refused(f"page not allowed: {app_path}")
        _endpoint, route_path, query = matched
        status, headers, body = _wsgi_call(ctx, "GET", route_path, query)
        if status in (301, 302, 303, 307, 308):
            location = _header(headers, "Location")
            nxt = _split_internal(location, ctx, route_path)
            if not nxt:
                raise Refused("redirect outside app")
            current = nxt[0]
            continue
        html = _decode(body, headers)
        page, _errors = _parse_html(html, app_path, status, ctx)
        return page
    raise Refused("too many redirects")


def open_page(path):
    """Open an allowed GET page inside the app and return a Page."""
    ctx = _context()
    return _open(ctx, path)


def _values_dict(values):
    if values is None:
        return {}
    if isinstance(values, dict):
        return {str(k): ("" if v is None else str(v)) for k, v in values.items()}
    result = {}
    for item in values:
        if not isinstance(item, dict) or "name" not in item:
            raise Refused("invalid field entry")
        name = str(item["name"])
        val = item.get("value", "")
        result[name] = "" if val is None else str(val)
    return result


def _display(fld, value):
    if fld.type == "checkbox":
        return "yes" if value else "no"
    if fld.options:
        for opt_val, opt_label in fld.options:
            if opt_val == value:
                return opt_label
    return value


def _pick_button(buttons, wanted):
    if not buttons:
        if wanted is not None:
            raise Refused(f"unknown button: {wanted}")
        return None
    if wanted is None:
        return buttons[0]
    target = str(wanted).strip().lower()
    for btn in buttons:
        if target in (
            btn.value.lower(),
            btn.label.lower(),
            f"{btn.name}={btn.value}".lower(),
        ):
            return btn
    raise Refused(f"unknown button: {wanted}")


def prepare(path, form, values, button=None, photo=False):
    """Open `path`, validate and fill form `form`, and return a Prepared submission."""
    ctx = _context()
    if photo and not rules.PHOTO:
        raise Refused("photos are not allowed")
    page = _open(ctx, path)
    chosen_form = next((f for f in page.forms if f.number == form), None)
    if chosen_form is None:
        raise Refused(f"form not found: {form}")
    matched = _match(ctx, chosen_form.path, "POST")
    if not matched or matched[0] not in rules.ACTIONS:
        raise Refused(f"action not allowed: {chosen_form.path}")
    endpoint = matched[0]
    mode = rules.ACTIONS[endpoint]

    by_name = {f.name: f for f in chosen_form.fields}
    supplied = _values_dict(values)
    for name in supplied:
        if name not in by_name:
            raise Refused(f"unknown field: {name}")

    body = list(chosen_form.hidden)
    changes = []
    fields = []
    photo_field = ""
    for fld in chosen_form.fields:
        old_val = fld.value
        if fld.type == "file":
            if photo and not photo_field:
                photo_field = fld.name
            continue
        if fld.name in supplied:
            raw = supplied[fld.name]
            if fld.type == "checkbox":
                checked_val = fld.options[0][0] if fld.options else "on"
                low = raw.strip().lower()
                if low == checked_val.lower() or low in TRUE_VALUES:
                    new_val = checked_val
                elif low in FALSE_VALUES:
                    new_val = ""
                else:
                    raise Refused(f"invalid checkbox value for {fld.name}")
            elif fld.type in ("select", "radio"):
                allowed = {opt_val for opt_val, _lbl in fld.options}
                if raw not in allowed:
                    raise Refused(f"invalid option for {fld.name}")
                new_val = raw
            else:
                new_val = raw
        else:
            new_val = old_val

        changed = new_val != old_val
        if changed:
            changes.append((fld.label, _display(fld, old_val), _display(fld, new_val)))
        if changed or new_val != "":
            fields.append((fld.label, _display(fld, old_val), _display(fld, new_val), changed))

        if fld.type == "checkbox":
            if new_val:
                body.append((fld.name, new_val))
        else:
            body.append((fld.name, new_val))

    if photo and not photo_field:
        raise Refused("form has no photo field")

    chosen_button = _pick_button(chosen_form.buttons, button)
    if chosen_button and chosen_button.name:
        body.append((chosen_button.name, chosen_button.value))

    btn_label = chosen_button.label if chosen_button else ""
    return Prepared(
        endpoint=endpoint,
        method="POST",
        path=chosen_form.path,
        body=body,
        title=_clean(page.heading) or _clean(btn_label),
        button=btn_label,
        changes=changes,
        mode=mode,
        fields=fields,
        photo_field=photo_field,
    )


_PHOTO_EXT = {
    "image/jpeg": ".jpg",
    "image/png": ".png",
    "image/webp": ".webp",
}


def _photo_part(prepared, photo):
    if photo is None:
        return None
    first, second = photo
    if isinstance(first, (bytes, bytearray)):
        if not prepared.photo_field:
            raise Refused("form has no photo field")
        mime = str(second or "application/octet-stream")
        ext = _PHOTO_EXT.get(mime.lower(), ".bin")
        storage = FileStorage(
            stream=io.BytesIO(bytes(first)),
            filename=f"photo{ext}",
            content_type=mime,
        )
        return (prepared.photo_field, storage)
    return (first, second)


def send(prepared, photo=None):
    """Submit a Prepared form once. Exceptions give state 'gone', never a retry."""
    ctx = _context()
    if prepared.endpoint not in rules.ACTIONS:
        raise Refused(f"action not allowed: {prepared.endpoint}")
    matched = _match(ctx, prepared.path, "POST")
    if not matched or matched[0] != prepared.endpoint:
        raise Refused(f"action mismatch: {prepared.path}")
    _endpoint, route_path, query = matched
    photo_part = _photo_part(prepared, photo)

    try:
        status, headers, body = _wsgi_call(ctx, "POST", route_path, query, prepared.body, photo=photo_part)
    except Exception:
        return {"state": "gone", "path": prepared.path, "text": "", "errors": []}

    if status in (301, 302, 303, 307, 308):
        location = _header(headers, "Location")
        target = _split_internal(location, ctx, route_path)
        if not target:
            return {"state": "done", "path": location or prepared.path, "text": "", "errors": []}
        target_path = target[0]
        next_match = _match(ctx, target_path, "GET")
        if next_match and next_match[0] in rules.PAGES:
            try:
                next_page = _open(ctx, target_path)
                return {"state": "done", "path": next_page.path, "text": next_page.text, "errors": []}
            except Exception:
                return {"state": "done", "path": target_path, "text": "", "errors": []}
        return {"state": "done", "path": target_path, "text": "", "errors": []}

    if status in (404, 410):
        return {"state": "gone", "path": prepared.path, "text": "", "errors": []}

    if status >= 500:
        return {"state": "gone", "path": prepared.path, "text": "", "errors": []}

    html = _decode(body, headers)
    page, errors = _parse_html(html, prepared.path, status, ctx)
    if status in (200, 204):
        return {"state": "done", "path": page.path, "text": page.text, "errors": []}
    return {"state": "errors", "path": page.path, "text": page.text, "errors": errors}
