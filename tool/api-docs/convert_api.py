#!/usr/bin/env python3
"""Write the API JSON that generate_api_docs.py reads from a compiled Camp library.

Usage: convert_api.py CAMPC LIBRARY.wir OUTPUT.json

The compiler prints the library's public API as Camp source with its documentation comments
(`campc metadata camp`), and the syntax tree of that text (`campc parse`). This script turns the two into JSON.
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

TYPE_KEYWORDS = {"class", "struct", "interface", "enum", "newtype"}
PARAMETER_KINDS = {"VALUE_PARAMETER", "EXPLICIT_THIS_PARAMETER", "THIS_PARAMETER", "SIZEOF_PARAMETER", "WITHIN_PARAMETER"}
VISIBILITIES = {"public", "export", "internal"}
# Words that start a parameter and are stored apart from its type.
PARAMETER_MODIFIERS = {"in", "out", "thrown", "within", "prep", "ref"}
DOC_COMMANDS = {"summary", "remarks", "returns", "example", "see", "deprecated", "overload", "category"}
COMMAND_RE = re.compile(r"@([a-z]+)(?:\s+(.*))?$")
PARAMETER_DOC_RE = re.compile(r"- ([A-Za-z_]\w*):\s*(.*)$")
REFERENCE_RE = re.compile(r"\[([A-Za-z_][\w.:]*)(<[\w, ]+>)?\](?!\()")


class Converter:
    def __init__(self, source: bytes, tree: dict[str, Any]) -> None:
        self.source = source
        self.tree = tree
        self.namespace = ""
        self.ids: dict[str, int] = {}
        self.references: dict[str, str] = {}
        self.pending: list[tuple[dict[str, Any], str | None, set[str]]] = []
        self.unresolved: set[str] = set()

    def text(self, node: dict[str, Any]) -> str:
        span = node["span"]
        text = self.source[span["start"] : span["start"] + span["length"]].decode("utf-8")
        return self.plain(text)

    def between(self, first: dict[str, Any], last: dict[str, Any]) -> str:
        """Returns the text from the start of [first] to the start of [last]."""
        text = self.source[first["span"]["start"] : last["span"]["start"]].decode("utf-8")
        return self.plain(text)

    def plain(self, text: str) -> str:
        """Returns [text] on one line, and without `Std::`, which Camp code can always leave out."""
        return re.sub(r"\bStd::", "", re.sub(r"\s+", " ", text)).strip()

    def unique_id(self, base: str) -> str:
        count = self.ids.get(base, 0) + 1
        self.ids[base] = count
        return base if count == 1 else f"{base}#{count}"

    # Documentation

    def doc_lines(self, node: dict[str, Any]) -> list[str]:
        """Returns the `///` lines directly above [node]."""
        lines = self.source[: node["span"]["start"]].decode("utf-8").split("\n")[:-1]
        result: list[str] = []
        while lines and (line := lines.pop().strip()).startswith("///"):
            line = line[3:]
            result.append(line[1:] if line.startswith(" ") else line)
        return result[::-1]

    def read_docs(self, lines: list[str], names: set[str]) -> tuple[list[dict[str, Any]], dict[str, str]]:
        """Splits a comment into its commands, and the text for each parameter in [names]."""
        items: list[tuple[str, list[str]]] = [("summary", [])]
        parameters: dict[str, list[str]] = {}
        current = items[0][1]
        fenced = False
        for line in lines:
            if line.lstrip().startswith("```"):
                fenced = not fenced
            elif not fenced:
                command = COMMAND_RE.match(line)
                parameter = PARAMETER_DOC_RE.match(line)
                if command and command.group(1) in DOC_COMMANDS:
                    current = [command.group(2) or ""]
                    items.append((command.group(1), current))
                    continue
                if parameter and parameter.group(1) in names:
                    current = parameters[parameter.group(1)] = [parameter.group(2)]
                    continue
            current.append(line)
        metadata = [{"name": name, "content": "\n".join(body).strip()} for name, body in items]
        return [item for item in metadata if item["content"]], {name: "\n".join(body).strip() for name, body in parameters.items()}

    def add_docs(self, target: dict[str, Any], node: dict[str, Any], attributes: list[dict[str, str]], owner: str | None) -> None:
        parameters = {item["name"]: item for item in target.get("parameters", []) + target.get("typeParameters", [])}
        metadata, texts = self.read_docs(self.doc_lines(node), set(parameters))
        names = set(parameters)
        if attributes or metadata:
            target["metadata"] = attributes + metadata
            self.pending.append((target, owner, names))
        for name, text in texts.items():
            parameters[name].setdefault("metadata", []).append({"name": "summary", "content": text})
            self.pending.append((parameters[name], owner, names))

    def link_references(self) -> None:
        """Replaces each `[Name]` outside code by the `%s` form that the page generator links."""
        for target, owner, names in self.pending:
            for item in target["metadata"]:
                if item["name"] == "example" or "content" not in item:
                    continue
                symbols: list[dict[str, str]] = []

                def replace(match: re.Match[str]) -> str:
                    name = match.group(1)
                    key = name.replace("::", ".").removeprefix(self.namespace + ".")
                    ref = None if name in names else self.references.get(f"{owner}.{key}") or self.references.get(key)
                    if ref is None and name not in names:
                        self.unresolved.add(name)
                        return match.group(0)
                    symbols.append({"ref": ref or name, "text": name + (match.group(2) or "")})
                    return "%s"

                parts = re.split(r"(`[^`]*`)", item["content"])
                item["content"] = "".join(part if part.startswith("`") else REFERENCE_RE.sub(replace, part.replace("%", "%%")) for part in parts)
                if symbols:
                    item["symbols"] = symbols

    # Declarations

    def attributes(self, node: dict[str, Any]) -> list[dict[str, str]]:
        result = []
        for child in node["children"]:
            if child["kind"] != "ATTRIBUTE":
                continue
            match = re.match(r"@(\w+)(?:\((.*)\))?$", self.text(child), re.DOTALL)
            if match is None:
                raise ValueError(f"unexpected attribute: {self.text(child)}")
            item = {"name": match.group(1)}
            if match.group(2) is not None:
                item["content"] = match.group(2).strip('"')
            result.append(item)
        return result

    def parameter(self, node: dict[str, Any], owner_id: str, index: int) -> dict[str, Any]:
        children = [child for child in node["children"] if child["kind"] != "ATTRIBUTE"]
        result: dict[str, Any] = {}
        if node["kind"] == "SIZEOF_PARAMETER":
            target = self.text(children[2])
            result = {"name": f"sizeof_{target}", "capability": "sizeof", "type": "nuint", "targetType": target}
        elif node["kind"] == "WITHIN_PARAMETER":
            result = {"name": children[-1]["text"], "modifier": "within", "type": "Allocator*"}
        else:
            equals = next((i for i, child in enumerate(children) if child.get("text") == "="), len(children))
            head = children[:equals]
            named = len(head) > 1 and head[-1]["kind"] == "IDENTIFIER" or node["kind"] == "THIS_PARAMETER"
            words = (self.between(head[0], head[-1]) if named else self.text({"span": {
                "start": head[0]["span"]["start"],
                "length": head[-1]["span"]["start"] + head[-1]["span"]["length"] - head[0]["span"]["start"]}})).split(" ")
            overload = False
            modifiers = []
            while words and (words[0] in PARAMETER_MODIFIERS or words[0] == "overload"):
                word = words.pop(0)
                if word == "overload":
                    overload = True
                else:
                    modifiers.append(word)
            result = {"name": head[-1]["text"] if named else f"arg{index + 1}"}
            if modifiers:
                result["modifier"] = " ".join(modifiers)
            if overload:
                result["overload"] = True
            result["type"] = " ".join(words)
            if equals < len(children):
                start = children[equals + 1]["span"]["start"]
                end = node["span"]["start"] + node["span"]["length"]
                result["defaultValue"] = self.plain(self.source[start:end].decode("utf-8"))
        attributes = self.attributes(node)
        if attributes:
            result["metadata"] = attributes
        return {"id": f"{owner_id}/parameter:{result['name']}", **result}

    def parameters(self, node: dict[str, Any], owner_id: str) -> list[dict[str, Any]]:
        listing = next((child for child in node["children"] if child["kind"] == "PARAMETER_LIST"), None)
        if listing is None:
            return []
        nodes = [child for child in listing["children"] if child["kind"] != "SYMBOL"]
        for child in nodes:
            if child["kind"] not in PARAMETER_KINDS:
                raise ValueError(f"unexpected parameter: {child['kind']}: {self.text(child)}")
        return [self.parameter(child, owner_id, index) for index, child in enumerate(nodes)]

    def type_parameters(self, node: dict[str, Any], owner_id: str) -> list[dict[str, Any]]:
        listing = next((child for child in node["children"] if child["kind"] == "GENERIC_PARAMETER_LIST"), None)
        result = []
        for child in listing["children"] if listing else []:
            if child["kind"] != "GENERIC_PARAMETER":
                continue
            name, _, constraint = self.text(child).partition(":")
            item = {"id": f"{owner_id}/type-parameter:{name.strip()}", "name": name.strip()}
            if constraint:
                item["constraint"] = constraint.strip()
            result.append(item)
        return result

    def member(self, node: dict[str, Any], docs: dict[str, Any], owner: dict[str, Any] | None, require: str | None) -> tuple[str, dict[str, Any]]:
        """Converts a function, a field or a constant and returns the list that it belongs to."""
        children = node["children"]
        listing = next((i for i, child in enumerate(children) if child["kind"] == "PARAMETER_LIST"), None)
        generic = next((i for i, child in enumerate(children) if child["kind"] == "GENERIC_PARAMETER_LIST"), None)
        assignment = next((i for i, child in enumerate(children) if child["kind"] == "ASSIGNMENT"), None)
        stops = [i for i in (listing, generic, assignment) if i is not None]
        name_at = (min(stops) if stops else len(children) - 1) - 1
        name = children[name_at]["text"]
        first_type = name_at
        if name_at and children[name_at - 1]["kind"] == "OUT_OF_SCOPE_OWNER_TYPE":
            first_type = name_at - 1
            name = self.text(children[name_at - 1]).rstrip(".") + "." + name
        destructor = children[name_at - 1].get("text") == "~" if name_at else False
        words = []
        start = 0
        while start < first_type and children[start]["kind"] in {"ATTRIBUTE", "MEMBER_DECLARATOR"}:
            if children[start]["kind"] == "MEMBER_DECLARATOR":
                words.append(self.text(children[start]))
            start += 1
        type_text = "" if destructor or start == first_type else self.between(children[start], children[first_type])
        function = listing is not None
        prefix = owner["id"] + "/" if owner else ""
        kind = "function" if function else "field" if owner else "variable"
        base = f"{prefix}{kind}:{name}" if owner else f"{kind}:{self.namespace}::{name}"
        result: dict[str, Any] = {"id": self.unique_id(base if not destructor else f"{prefix}{kind}:~{name}")}
        if not owner:
            result["kind"] = kind
        result["name"] = "~" + name if destructor else name
        visibility = next((word for word in words if word in VISIBILITIES), None)
        if visibility:
            result["visibility"] = visibility
        if require:
            result["require"] = require
        if destructor:
            result["modifier"] = "destructor"
        elif function and owner and name == owner["name"] and not type_text:
            result["modifier"] = "constructor"
        elif function:
            modifier = next((word for word in words if word in {"static", "virtual", "abstract", "override", "sealed"}), None)
            if modifier:
                result["modifier"] = modifier
        elif "static" in words or first_type != name_at:
            result["static"] = True
        if "async" in words or type_text.startswith("async "):
            result["async"] = True
            type_text = type_text.removeprefix("async ")
        if function:
            result["returnType"] = type_text or (owner["name"] if result.get("modifier") == "constructor" else "void")
            type_parameters = self.type_parameters(node, result["id"])
            if type_parameters:
                result["typeParameters"] = type_parameters
            parameters = self.parameters(node, result["id"])
            if parameters:
                result["parameters"] = parameters
            if re.match(r"[gs]et[A-Z0-9_]", name) and not result["returnType"].startswith("prep "):
                result["propertyName"] = name[3:]
            # The library's interface shows an async function in its final form, with the callback that completes it.
            if name.endswith("Async") and parameters and " once " in f" {parameters[-1]['type']} ":
                result["async"] = True
        else:
            result["type"] = type_text
            if "inline" in words:
                result["inline"] = True
            if assignment is not None and "inline" in words:
                value = re.sub(r"\s*;$", "", self.text(children[assignment])).removeprefix("=").strip()
                value = re.sub(r"^\(\w+\)(-?\d+)$", r"\1", value)
                result["value"] = int(value) if re.fullmatch(r"-?\d+", value) else value
        # `[name]` in a comment can name a member of the type that the function extends.
        receiver = next((item["type"] for item in result.get("parameters", []) if item["name"] == "this"), "")
        extended = re.search(r"\w+(?=[^\w]*$)", re.sub(r"<.*>", "", receiver))
        self.add_docs(result, docs, self.attributes(node), owner["name"] if owner else extended.group(0) if extended else None)
        return "functions" if function else "fields", result

    def type(self, node: dict[str, Any], docs: dict[str, Any], require: str | None) -> dict[str, Any]:
        children = node["children"]
        keyword_at = next(i for i, child in enumerate(children) if child.get("text") in TYPE_KEYWORDS)
        words = [self.text(child) for child in children[:keyword_at] if child["kind"] == "TYPE_DECLARATOR"]
        kind = children[keyword_at]["text"]
        name = children[keyword_at + 1]["text"]
        if kind == "class" and "static" in words:
            kind = "staticClass"
        result: dict[str, Any] = {"id": f"{kind}:{self.namespace}::{name}", "kind": kind, "name": name}
        visibility = next((word for word in words if word in VISIBILITIES), None)
        if visibility:
            result["visibility"] = visibility
        if require:
            result["require"] = require
        modifier = next((word for word in words if word in {"abstract", "fixed", "sealed", "shadow"}), None)
        if modifier:
            result["modifier"] = modifier
        type_parameters = self.type_parameters(node, result["id"])
        if type_parameters:
            result["typeParameters"] = type_parameters
        bases = next((child for child in children if child["kind"] == "UNDERLYING_TYPE_LIST"), None)
        if bases is not None:
            types = [child for child in bases["children"] if child["kind"] != "SYMBOL"]
            if types[0]["kind"] == "CALLABLE_TYPE":
                callable_children = types[0]["children"]
                listing = next(i for i, child in enumerate(callable_children) if child["kind"] == "PARAMETER_LIST")
                result["callableType"] = callable_children[0]["text"]
                result["returnType"] = self.between(callable_children[1], callable_children[listing])
                result["parameters"] = self.parameters(types[0], result["id"])
            elif kind in {"enum", "newtype"}:
                result["underlyingType"] = self.text(types[0])
            else:
                result["baseTypes"] = [self.text(child) for child in types]
        scope = next((child for child in children if child["kind"] == "TYPE_DECLARATION_SCOPE"), None)
        for child in scope["children"] if scope else []:
            if child["kind"] in {"SYMBOL"}:
                continue
            if child["kind"] == "ENUM_VALUE_LIST":
                result["values"] = self.enum_values(child, result)
                continue
            member_docs, child, member_require = self.unwrap(child)
            if child["kind"] != "MEMBER_DECLARATION":
                raise ValueError(f"unexpected member of {name}: {child['kind']}: {self.text(child)[:80]}")
            group, member = self.member(child, member_docs, result, member_require)
            result.setdefault(group, []).append(member)
        self.add_docs(result, docs, self.attributes(node), name)
        return result

    def enum_values(self, node: dict[str, Any], owner: dict[str, Any]) -> list[dict[str, Any]]:
        result = []
        next_value: int | None = 0
        for child in node["children"]:
            if child["kind"] == "SYMBOL":
                continue
            if child["kind"] != "ENUM_VALUE":
                raise ValueError(f"unexpected enum value: {child['kind']}")
            parts = [part for part in child["children"] if part["kind"] != "ATTRIBUTE"]
            name = parts[0]["text"]
            value: dict[str, Any] = {"id": f"{owner['id']}/value:{name}", "name": name, "type": owner["name"]}
            if len(parts) > 2:
                expression = self.text(parts[2])
                next_value = int(expression) if re.fullmatch(r"-?\d+", expression) else None
                value["value"] = expression if next_value is None else next_value
            elif next_value is not None:
                value["value"] = next_value
            next_value = None if next_value is None else next_value + 1
            self.add_docs(value, child, self.attributes(child), owner["name"])
            result.append(value)
        return result

    def unwrap(self, node: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any], str | None]:
        """Returns the node that carries the documentation, the declaration inside `requires (...)`, and its condition."""
        if node["kind"] != "REQUIREMENT_SCOPE":
            return node, node, None
        condition = self.text(node["children"][2])
        if condition.startswith("(") and condition.endswith(")"):
            condition = condition[1:-1]
        return node, node["children"][-1], condition

    def convert(self) -> dict[str, Any]:
        declarations = []
        for child in self.tree["children"]:
            if child["kind"] == "END_OF_FILE":
                continue
            if child["kind"] == "NAMESPACE_DECLARATION":
                if self.namespace:
                    raise ValueError("the library declares more than one namespace")
                self.namespace = self.text(child["children"][1])
                continue
            docs, node, require = self.unwrap(child)
            # Only the library's own tests can use these.
            if require == "TEST_MODULE":
                continue
            if node["kind"] == "TYPE_DECLARATION":
                declarations.append(self.type(node, docs, require))
            elif node["kind"] == "MEMBER_DECLARATION":
                declarations.append(self.member(node, docs, None, require)[1])
            elif node["kind"] == "ALIAS_DECLARATION":
                name, target = (part.strip() for part in self.text(node).split(" alias ")[1].rstrip(";").split("=", 1))
                alias = {"id": f"alias:{self.namespace}::{name}", "kind": "alias", "name": name, "visibility": "public", "target": target}
                self.add_docs(alias, docs, [], None)
                declarations.append(alias)
            else:
                raise ValueError(f"unexpected declaration: {node['kind']}: {self.text(node)[:80]}")
        for declaration in declarations:
            self.references.setdefault(declaration["name"], declaration["id"])
        for declaration in declarations:
            for group in ("fields", "functions", "values"):
                for item in declaration.get(group, []):
                    self.references.setdefault(f"{declaration['name']}.{item['name']}", item["id"])
        self.link_references()
        return {
            "format": "camp.metadata",
            "version": 2,
            "module": {"name": self.namespace, "namespace": self.namespace},
            "view": {"visibility": "public", "level": "source", "generated": False},
            "declarations": declarations,
        }


def main() -> None:
    if len(sys.argv) != 4:
        raise SystemExit(__doc__)
    compiler, library, output = sys.argv[1:]
    source = subprocess.run([compiler, "metadata", "camp", library], check=True, stdout=subprocess.PIPE).stdout
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "api.camp"
        path.write_bytes(source)
        parsed = subprocess.run([compiler, "parse", str(path), "--result-format", "json", "--syntax-detail", "minimal"],
            check=True, stdout=subprocess.PIPE).stdout
    tree = json.loads(parsed)
    if tree["status"] != 0:
        raise SystemExit(f"error: {compiler} could not parse the API of {library}")
    converter = Converter(source, tree["syntax"])
    result = converter.convert()
    Path(output).write_text(json.dumps(result, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
    for name in sorted(converter.unresolved):
        print(f"note: {library}: [{name}] in a documentation comment names no public declaration", file=sys.stderr)


if __name__ == "__main__":
    main()
