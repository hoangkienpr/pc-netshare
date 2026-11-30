"""UPnP/DIAL/SCPD/SOAP — phần HTTP của Screen Cast Receiver."""
from __future__ import annotations

import re

from .cast_service import CAST, DIAL_APPS, UUID, _xml

SCPD_AVTRANSPORT = """<?xml version="1.0" encoding="UTF-8"?>
<scpd xmlns="urn:schemas-upnp-org:service-1-0"><specVersion><major>1</major><minor>0</minor></specVersion>
<actionList>
<action><name>SetAVTransportURI</name><argumentList><argument><name>InstanceID</name><direction>in</direction><relatedStateVariable>A_ARG_TYPE_InstanceID</relatedStateVariable></argument><argument><name>CurrentURI</name><direction>in</direction><relatedStateVariable>AVTransportURI</relatedStateVariable></argument></argumentList></action>
<action><name>Play</name><argumentList><argument><name>InstanceID</name><direction>in</direction><relatedStateVariable>A_ARG_TYPE_InstanceID</relatedStateVariable></argument></argumentList></action>
<action><name>Stop</name><argumentList><argument><name>InstanceID</name><direction>in</direction><relatedStateVariable>A_ARG_TYPE_InstanceID</relatedStateVariable></argument></argumentList></action>
<action><name>Pause</name><argumentList><argument><name>InstanceID</name><direction>in</direction><relatedStateVariable>A_ARG_TYPE_InstanceID</relatedStateVariable></argument></argumentList></action>
<action><name>GetTransportInfo</name><argumentList><argument><name>InstanceID</name><direction>in</direction><relatedStateVariable>A_ARG_TYPE_InstanceID</relatedStateVariable></argument><argument><name>CurrentTransportState</name><direction>out</direction><relatedStateVariable>TransportState</relatedStateVariable></argument></argumentList></action>
<action><name>GetPositionInfo</name><argumentList><argument><name>InstanceID</name><direction>in</direction><relatedStateVariable>A_ARG_TYPE_InstanceID</relatedStateVariable></argument><argument><name>TrackURI</name><direction>out</direction><relatedStateVariable>AVTransportURI</relatedStateVariable></argument></argumentList></action>
<action><name>GetMediaInfo</name><argumentList><argument><name>InstanceID</name><direction>in</direction><relatedStateVariable>A_ARG_TYPE_InstanceID</relatedStateVariable></argument><argument><name>CurrentURI</name><direction>out</direction><relatedStateVariable>AVTransportURI</relatedStateVariable></argument></argumentList></action>
</actionList><serviceStateTable/></scpd>"""

SCPD_RENDERING = """<?xml version="1.0" encoding="UTF-8"?>
<scpd xmlns="urn:schemas-upnp-org:service-1-0"><specVersion><major>1</major><minor>0</minor></specVersion>
<actionList>
<action><name>SetVolume</name><argumentList><argument><name>InstanceID</name><direction>in</direction><relatedStateVariable>A_ARG_TYPE_InstanceID</relatedStateVariable></argument><argument><name>DesiredVolume</name><direction>in</direction><relatedStateVariable>Volume</relatedStateVariable></argument></argumentList></action>
<action><name>GetVolume</name><argumentList><argument><name>CurrentVolume</name><direction>out</direction><relatedStateVariable>Volume</relatedStateVariable></argument></argumentList></action>
<action><name>SetMute</name><argumentList><argument><name>DesiredMute</name><direction>in</direction><relatedStateVariable>Mute</relatedStateVariable></argument></argumentList></action>
<action><name>GetMute</name><argumentList><argument><name>CurrentMute</name><direction>out</direction><relatedStateVariable>Mute</relatedStateVariable></argument></argumentList></action>
</actionList><serviceStateTable/></scpd>"""


def description_xml(origin):
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<root xmlns="urn:schemas-upnp-org:device-1-0">
<specVersion><major>1</major><minor>0</minor></specVersion>
<URLBase>{_xml(origin)}</URLBase>
<device>
<deviceType>urn:schemas-upnp-org:device:MediaRenderer:1</deviceType>
<friendlyName>PC NetShare Receiver</friendlyName>
<manufacturer>PC NetShare</manufacturer>
<modelDescription>Screen Cast Receiver</modelDescription>
<modelName>PC NetShare</modelName><modelNumber>1.0</modelNumber>
<UDN>uuid:{UUID}</UDN>
<presentationURL>{_xml(origin)}/</presentationURL>
<iconList><icon><mimetype>image/png</mimetype><width>48</width><height>48</height><depth>24</depth><url>/favicon.png</url></icon></iconList>
<serviceList>
<service><serviceType>urn:schemas-upnp-org:service:AVTransport:1</serviceType><serviceId>urn:upnp-org:serviceId:AVTransport</serviceId><SCPDURL>/avtransport.xml</SCPDURL><controlURL>/avtransport/control</controlURL><eventSubURL>/avtransport/event</eventSubURL></service>
<service><serviceType>urn:schemas-upnp-org:service:RenderingControl:1</serviceType><serviceId>urn:upnp-org:serviceId:RenderingControl</serviceId><SCPDURL>/renderingcontrol.xml</SCPDURL><controlURL>/renderingcontrol/control</controlURL><eventSubURL>/renderingcontrol/event</eventSubURL></service>
</serviceList></device></root>"""


def _dial_apps_xml():
    apps = "".join(f"<app><name>{name}</name></app>" for name in DIAL_APPS)
    return (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<apps xmlns="urn:dial-multiscreen-org:schemas:dial" dialVer="2.1">'
        f"{apps}</apps>"
    )


def _dial_app_xml(name, state="running"):
    return (
        '<?xml version="1.0" encoding="UTF-8"?>'
        f'<application xmlns="urn:dial-multiscreen-org:schemas:dial" '
        'xmlns:ns2="urn:schemas-xmlsoap-org:ws-2005-04-13" dialVer="2.1">'
        f"<name>{_xml(name)}</name><options allowStop=\"true\"/>"
        f"<state>{state}</state><link rel=\"run\" href=\"run\"/></application>"
    )


def handle_upnp_get(handler, route):
    if route == "/description.xml":
        host = str(getattr(handler, "headers", {}).get("Host") or "")
        origin = "http://" + (host or f"127.0.0.1:{CAST.http_port}")
        handler._send_bytes(description_xml(origin).encode("utf-8"),
                            "application/xml; charset=utf-8")
        return True
    if route == "/avtransport.xml":
        handler._send_bytes(SCPD_AVTRANSPORT.encode("utf-8"), "application/xml; charset=utf-8")
        return True
    if route == "/renderingcontrol.xml":
        handler._send_bytes(SCPD_RENDERING.encode("utf-8"), "application/xml; charset=utf-8")
        return True
    if route in ("/dial", "/dial/apps"):
        handler._send_bytes(_dial_apps_xml().encode("utf-8"), "application/xml; charset=utf-8")
        return True
    if route.startswith("/dial/apps/"):
        name = route[len("/dial/apps/"):].strip("/")
        if name not in DIAL_APPS:
            handler._json({"error": "App không hỗ trợ"}, 404)
            return True
        state = "running" if CAST.current_app == name else "stopped"
        handler._send_bytes(_dial_app_xml(name, state).encode("utf-8"),
                            "application/xml; charset=utf-8")
        return True
    if route == "/ssdp/device-desc.xml":
        handler._send_bytes(CAST.dial_descriptor().encode("utf-8"),
                            "application/xml; charset=utf-8")
        return True
    return False


def _soap_response(service, action, values):
    tag = f"u:{action}Response"
    body = "".join(f"<{key}>{_xml(value)}</{key}>" for key, value in values.items())
    return (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<s:Envelope xmlns:s="http://schemas.xmlsoap.org/soap/envelope/" '
        's:encodingStyle="http://schemas.xmlsoap.org/soap/encoding/">'
        f'<s:Body><{tag} xmlns:u="urn:schemas-upnp-org:service:{service}:1">'
        f"{body}</{tag}></s:Body></s:Envelope>"
    )


def _soap_action(text):
    match = re.search(
        r"<(?:\w+:)?(SetAVTransportURI|Play|Stop|Pause|GetTransportInfo|"
        r"GetPositionInfo|GetMediaInfo)\b",
        text,
    )
    if match:
        return match.group(1)
    return ""


def handle_upnp_post(handler, route, raw):
    text = raw.decode("utf-8", "replace") if isinstance(raw, bytes) else str(raw or "")
    if route in ("/avtransport/control", "/upnp/control/AVTransport1"):
        action = _soap_action(text)
        if not action:
            header = str(getattr(handler, "headers", {}).get("SOAPAction") or "")
            match = re.search(r"#(\w+)", header)
            action = match.group(1) if match else ""
        values = {}
        for key in ("CurrentURI", "CurrentURIMetaData"):
            match = re.search(f"<{key}>(.*?)</{key}>", text, re.S)
            if match:
                values[key] = match.group(1)
        if action == "SetAVTransportURI":
            uri = values.get("CurrentURI", "")
            if not uri and values.get("CurrentURIMetaData"):
                match = re.search(r"<res[^>]*>(.*?)</res>", values["CurrentURIMetaData"], re.S)
                if match:
                    uri = match.group(1)
            CAST.set_media_uri(uri)
            result = {}
        elif action == "Play":
            CAST.launch(CAST.current_uri, CAST.current_app or "Browser", sender="DLNA")
            result = {}
        elif action == "Stop":
            CAST.stop_app()
            result = {}
        elif action == "Pause":
            CAST.transport_state = "PAUSED_PLAYBACK"
            result = {}
        elif action == "GetTransportInfo":
            state = {"PLAYING": "PLAYING",
                     "PAUSED_PLAYBACK": "PAUSED_PLAYBACK"}.get(CAST.transport_state, "STOPPED")
            result = {"CurrentTransportState": state, "CurrentTransportStatus": "OK",
                      "CurrentSpeed": "1"}
        elif action == "GetPositionInfo":
            result = {"Track": "1", "TrackDuration": "0:00:00",
                      "TrackURI": CAST.current_uri, "RelTime": "0:00:00",
                      "AbsTime": "0:00:00"}
        elif action == "GetMediaInfo":
            result = {"NrTracks": "1", "MediaDuration": "0:00:00",
                      "CurrentURI": CAST.current_uri, "PlayMedium": "NONE",
                      "RecordMedium": "NONE", "WriteStatus": "NOT_IMPLEMENTED"}
        else:
            result = {}
        handler._send_bytes(_soap_response("AVTransport", action, result).encode("utf-8"),
                            'text/xml; charset="utf-8"')
        return True

    if route in ("/renderingcontrol/control", "/upnp/control/RenderingControl1"):
        action = _soap_action(text)
        if not action:
            header = str(getattr(handler, "headers", {}).get("SOAPAction") or "")
            match = re.search(r"#(\w+)", header)
            action = match.group(1) if match else ""
        values = {}
        if action == "SetVolume":
            match = re.search(r"<DesiredVolume>(\d+)</DesiredVolume>", text)
            CAST.set_volume(int(match.group(1)) / 100 if match else 0.5)
        elif action == "GetVolume":
            values = {"CurrentVolume": int(CAST.volume * 100)}
        elif action == "SetMute":
            match = re.search(r"<DesiredMute>(\w+)</DesiredMute>", text)
            CAST.set_muted(bool(match and match.group(1).lower() == "true"))
        elif action == "GetMute":
            values = {"CurrentMute": 1 if CAST.muted else 0}
        handler._send_bytes(_soap_response("RenderingControl", action, values).encode("utf-8"),
                            'text/xml; charset="utf-8"')
        return True

    if route.startswith("/dial/apps/"):
        name = route[len("/dial/apps/"):].replace("/run", "").strip("/")
        if name not in DIAL_APPS:
            handler._json({"error": "App không hỗ trợ"}, 404)
            return True
        body = text.strip()
        CAST._record("dial_post", route=route, body=body[:300])
        params = {}
        if "=" in body:
            for part in body.split("&"):
                if "=" in part:
                    key, value = part.split("=", 1)
                    params[key.strip()] = value.strip()
        else:
            params = {"url": body}
        CAST.launch(CAST.resolve_url(params, name), name, sender="DIAL")
        handler.send_response(201)
        handler.send_header("location", f"/dial/apps/{name}/run")
        handler.send_header("timeout", "Second-3600")
        handler.send_header("Content-Length", "0")
        handler.end_headers()
        return True
    return False


def handle_dial_delete(handler, route):
    if route.startswith("/dial/apps/"):
        name = route[len("/dial/apps/"):].replace("/run", "").strip("/")
        CAST.stop_app(name)
        handler.send_response(200)
        handler.send_header("Content-Length", "0")
        handler.end_headers()
        return True
    return False
