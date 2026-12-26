<%doc>
Variables: opc_endpoint (e.g. opc.tcp://10.1.2.50:4840), view_name, project_name, view_w, view_h,
every string below goes through json.dumps so a quote or backslash cannot break the JSON;
nodes: list of node names (rtu.device.field, or <rtu>.status: 1 ok / 0 lost) -> tag "t<N>" named/addressed
"<node>" / "ns=2;s=<node>",
view_items, view_svg: JSON text from lock_view.
Tag type Double, not "number": FUXA 1.3.1 sends a write with no value for "number" until the first Good read.
</%doc>\
<%! import json %>\
{
  "devices": {
    "0": {"id": "0", "name": "FUXA Server", "enabled": true, "type": "FuxaServer", "property": {}, "tags": {}},
    "d_opc": {
      "id": "d_opc", "name": "opc", "enabled": true, "type": "OPCUA", "polling": 1000,
      "property": {"address": ${json.dumps(opc_endpoint)}},
      "tags": {
% for i, node in enumerate(nodes, 1):
        "t${i}": {"id": "t${i}", "name": ${json.dumps(node)}, "type": "Double",
          "address": ${json.dumps("ns=%s;s=%s" % (ns, node))}, "daq": {"enabled": false, "interval": 60, "restored": false}}${"," if i < len(nodes) else ""}
% endfor
      }
    }
  },
  "hmi": {
    "views": [
      {
        "id": "v_lock", "name": ${view_name}, "profile": {"width": ${view_w}, "height": ${view_h}, "bkcolor": "#ffffffff"},
        "variables": {},
        "items": ${view_items},
        "svgcontent": ${view_svg}
      }
    ],
    "layout": {"start": "v_lock", "navigation": {"mode": "void", "type": "inline", "items": []}, "header": {}}
  },
  "version": "1.01", "name": ${project_name}, "server": {"id": "0", "name": "FUXA Server", "type": "FuxaServer", "property": {}},
  "texts": [], "alarms": [], "recipes": []
}