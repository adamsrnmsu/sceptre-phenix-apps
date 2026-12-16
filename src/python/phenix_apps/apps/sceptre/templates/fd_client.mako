<%! from phenix_apps.apps.sceptre import modbus as modbus_xml %>\
<?xml version="1.0" encoding="utf-8"?>
<SCEPTRE>
    <field-device>
        <name>${name}</name>
        <comms>
<%
in_count = {}
out_count = {}
for config in server_configs:
    in_count[config.name] = 0
    out_count[config.name] = 0
# One client block per protocol family: a TCP and a serial server of the
# same protocol share the block, its connections and its command interface.
def family(protocol):
    return protocol.removesuffix('-serial')
families = sorted({family(proto.protocol) for x in server_configs for proto in x.protocols})
# Each client block serves its own command interface, so no two share a port.
command_ports = {'dnp3': 1330, 'modbus': 1331, 'bacnet': 1332, 'iec60870-5-104': 1333}
%>\
% for protocol in families:
    % if protocol == 'dnp3':
            <dnp3-client>
                <address>1</address>
                <scan-rate>5</scan-rate>
    % elif protocol == 'modbus':
            <modbus-client>
    % elif protocol == 'bacnet':
            <bacnet-client>
                <scan-rate>5</scan-rate>
    % elif protocol == 'iec60870-5-104':
            <iec60870-5-104-client>
    % else:
            <NOT IMPLEMENTED ERROR!>
    % endif
    % for config in server_configs:
        % for proto in config.protocols:
            % if family(proto.protocol) != protocol:
<% continue %>
	    % endif
            % if proto.protocol == 'dnp3':
                <dnp3-connection>
                    <endpoint>tcp://${config.ipaddr}:20000</endpoint>
                    <address>10</address>
            % elif proto.protocol == 'dnp3-serial':
                <dnp3-connection>
                    <endpoint>${client_serial[config.name, proto.protocol]}</endpoint>
                    <address>${config.ipaddr.split('.')[-1]}</address>
            % elif proto.protocol == 'modbus' or proto.protocol == 'modbus-serial':
${modbus_xml.connection_open(proto, config.ipaddr, client_serial.get((config.name, proto.protocol)), ' ' * 16, unit_id=1, child_indent='\t\t    ' if proto.protocol == 'modbus' else None)}
            % elif proto.protocol == 'bacnet':
                <bacnet-connection>
                    <endpoint>udp://${config.ipaddr}:47808</endpoint>
		    <instance>${config.counter}</instance>
            % elif proto.protocol == 'iec60870-5-104':
                <iec60870-5-104-connection>
                    <endpoint>tcp://${config.ipaddr}:2404</endpoint>
            % else:
                <NOT IMPLEMENTED ERROR!>
            % endif
            % for device in proto.devices:
                % for register in device.registers:
<%
input_regs = ['analog-input', 'binary-input',
              'input-register', 'discrete-input']
if register.regtype in input_regs:
    io_name = config.name+'_'+'I'+str(in_count[config.name])
    in_count[config.name] += 1
else:
    io_name = config.name+'_'+'O'+str(out_count[config.name])
    out_count[config.name] += 1
%>\
                    <${register.regtype}>
                        <address>${register.addr}</address>
                        % if register.regtype in ['holding-register', 'input-register']:
                        <max-value>${register.range[1]}</max-value>
                        <min-value>${register.range[0]}</min-value>
                        % endif
                        <tag>var_${io_name}</tag>
                    </${register.regtype}>
                % endfor
            % endfor
            % if proto.protocol == 'dnp3' or proto.protocol == 'dnp3-serial':
                </dnp3-connection>
            % elif proto.protocol == 'modbus' or proto.protocol == 'modbus-serial':
                </modbus-connection>
            % elif proto.protocol == 'bacnet':
                </bacnet-connection>
            % elif proto.protocol == 'iec60870-5-104':
                </iec60870-5-104-connection>
            % else:
                </NOT IMPLEMENTED ERROR!>
            % endif
        % endfor
    % endfor
    % if protocol in command_ports:
                <command-interface>tcp://${command_endpoint}:${command_ports[protocol]}</command-interface>
    % endif
    % if protocol == 'dnp3':
            </dnp3-client>
    % elif protocol == 'modbus':
            </modbus-client>
    % elif protocol == 'bacnet':
            </bacnet-client>
    % elif protocol == 'iec60870-5-104':
            </iec60870-5-104-client>
    % else:
            </NOT IMPLEMENTED ERROR!>
    %endif
% endfor
        </comms>
    </field-device>
</SCEPTRE>
