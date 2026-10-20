"""Parser 0: asciinema recording (.cast) -> XML.

Ported from host_pipeline.ipynb in AutoDocs-Winter2026 so the benchmark feeds
the models exactly what the current pipeline does.
"""
import json
import re
import sys
import xml.dom.minidom
import xml.etree.ElementTree as ET
from typing import Iterable

_INVALID_XML_CHARS = re.compile(r"[\x00-\x08\x0B\x0C\x0E-\x1F]")


def remove_invalid_xml_chars(s: str) -> str:
    return _INVALID_XML_CHARS.sub("", s)


def parse_recording(lines: Iterable[str]) -> ET.Element:
    """Header line becomes <recording> attributes; "i"/"o" events become
    <user_input>/<system_output> elements with a timestamp attribute."""
    root = None
    for line in lines:
        line = line.strip()
        if not line:
            continue

        if root is None:
            header = json.loads(line)
            root = ET.Element("recording")
            for key in ("version", "width", "height", "timestamp"):
                if key in header:
                    root.set(key, str(header[key]))
            continue

        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            print("Skipping line (could not parse JSON):", line, file=sys.stderr)
            continue
        if not isinstance(event, list) or len(event) < 3:
            continue

        timestamp, event_type, content = event[0], event[1], event[2]
        if event_type == "i":
            elem = ET.SubElement(root, "user_input")
        elif event_type == "o":
            elem = ET.SubElement(root, "system_output")
        else:
            continue
        elem.set("timestamp", str(timestamp))
        elem.text = remove_invalid_xml_chars(content)

    if root is None:
        raise ValueError("empty recording")
    return root


def cast_to_xml(cast_text: str) -> str:
    root = parse_recording(cast_text.splitlines())
    return xml.dom.minidom.parseString(ET.tostring(root, "utf-8")).toprettyxml(indent="  ")
