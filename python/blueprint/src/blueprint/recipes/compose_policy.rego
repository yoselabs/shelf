# Compose safety policy shipped in the engine. Existing consumers can still run their copied policy on YAML directly,
# no Docker CLI needed:
#   conftest test --combine --policy policy .config/blueprint.toml $(git ls-files 'compose.y*ml')
# --combine hands the policy every file at once as input[i] = {path, contents}. .config/blueprint.toml is one of
# them: its [[override]] tables are the exemptions, the same file and format every blueprint exception uses. (conftest
# 0.71.1 loads only .json and .yaml through --data, so the TOML cannot arrive as data.override; as an input it parses.)
# An override past its `expires` excuses nothing.
# Still honoured, with a warning that names the move: the old `x-policy-exempt` key (per service, or one top-level block
# {<service>: {<rule>: "why"}}) with a non-blank reason, and a run without --combine (the old command line; no overrides
# can be read then). Neither fails; both say what to change.
package main

import rego.v1

is_blueprint(f) if endswith(f.path, "blueprint.toml")

compose_files := [f | some f in input; not is_blueprint(f)] if is_array(input)

compose_files := [f | some f in input.blueprint_files; not is_blueprint(f)] if {
	is_object(input)
	input.blueprint_files
}

compose_files := [{"path": "compose", "contents": input}] if {
	not is_array(input)
	not input.blueprint_files
}

overrides := [o | some f in input; is_blueprint(f); some o in f.contents.override] if is_array(input)

overrides := [o | some f in input.blueprint_files; is_blueprint(f); some o in f.contents.override] if {
	is_object(input)
	input.blueprint_files
}

overrides := [] if {
	not is_array(input)
	not input.blueprint_files
}

# every (file, service name) pair
services contains [f.path, name] if {
	some f in compose_files
	some name, _ in f.contents.services
}

svc(path, name) := f.contents.services[name] if {
	some f in compose_files
	f.path == path
}

exempt(name, rule) if {
	some o in overrides
	o.id == concat(".", ["compose", rule])
	o.scope == concat(":", ["service", name])
	reasoned(o.reason)
	not lapsed(o)
}

# the old forms
exempt(name, rule) if {
	some f in compose_files
	reasoned(f.contents.services[name]["x-policy-exempt"][rule])
}

exempt(name, rule) if {
	some f in compose_files
	reasoned(f.contents["x-policy-exempt"][name][rule])
}

reasoned(reason) if {
	is_string(reason)
	trim_space(reason) != ""
}

# toml dates arrive as "2027-04-01" or "2027-04-01T00:00:00Z"; no expiry (an adr) never lapses
lapsed(o) if {
	is_string(o.expires)
	time.parse_ns("2006-01-02", substring(o.expires, 0, 10)) < time.now_ns()
}

warn contains msg if {
	not is_array(input)
	not input.blueprint_files
	msg := "conftest ran without --combine, so .config/blueprint.toml [[override]] entries are not read; run `conftest test --combine --policy policy .config/blueprint.toml <compose files>`"
}

deny contains msg if {
	some [path, name] in services
	svc(path, name).privileged == true
	not exempt(name, "privileged")
	msg := sprintf("%s: service %q: privileged: true gives the container the host; remove it; exception: blueprint exception add override compose.privileged --scope service:%s --reason <why> --expires <date>", [path, name, name])
}

deny contains msg if {
	some [path, name] in services
	svc(path, name).network_mode == "host"
	not exempt(name, "host_network")
	msg := sprintf("%s: service %q: network_mode: host bypasses the network model; remove host mode; exception: blueprint exception add override compose.host_network --scope service:%s --reason <why> --expires <date>", [path, name, name])
}

deny contains msg if {
	some [path, name] in services
	some v in svc(path, name).volumes
	src := bind_source(v)
	contains(src, "docker.sock")
	not exempt(name, "docker_socket")
	msg := sprintf("%s: service %q: mounts the docker socket (%s), which is root on the host; remove the mount; exception: blueprint exception add override compose.docker_socket --scope service:%s --reason <why> --expires <date>", [path, name, src, name])
}

bind_source(v) := split(v, ":")[0] if is_string(v)

bind_source(v) := v.source if {
	is_object(v)
	v.type == "bind"
}

deny contains msg if {
	some [path, name] in services
	some p in svc(path, name).ports
	published(p)
	not bound(p)
	not exempt(name, "unbound_port")
	msg := sprintf("%s: service %q: port %v is published on every interface; bind it to 127.0.0.1 or a host address; exception: blueprint exception add override compose.unbound_port --scope service:%s --reason <why> --expires <date>", [path, name, p, name])
}

# A bare container port allocates a host port on every interface; IPv6 addresses are bracketed.
published(p) if {
	is_string(p)
}

published(p) if is_number(p)

published(p) if {
	is_object(p)
	p.published
}

bound(p) if {
	is_string(p)
	parts := split(p, ":")
	count(parts) >= 3
	not startswith(p, ":")
	not contains(p, "$")
	not startswith(p, "0.0.0.0:")
	not startswith(p, "[::]:")
	not startswith(p, ":::")
}

bound(p) if {
	is_object(p)
	p.host_ip
	not contains(p.host_ip, "$")
	not p.host_ip in {"", "0.0.0.0", "::", "[::]"}
}

deny contains msg if {
	some [path, name] in services
	s := svc(path, name)
	not healthy(s)
	not exempt_health(name, s)
	msg := sprintf("%s: service %q: no healthcheck: add a Compose healthcheck or HEALTHCHECK in its own Dockerfile; exception: blueprint exception add override compose.healthcheck --scope service:%s", [path, name, name])
}

exempt_health(name, _) if exempt(name, "healthcheck")

exempt_health(_, s) if s["x-blueprint-one-shot"] == true

healthy(s) if {
	s.healthcheck.test
	not s.healthcheck.disable == true
	not s.healthcheck.test[0] == "NONE"
}

healthy(s) if {
	s["x-blueprint-image-healthcheck"] == true
	not s.healthcheck.disable == true
	not s.healthcheck.test[0] == "NONE"
}

# x-policy-exempt (the old per-service and top-level exemption) still excuses, with a warning: one override format, one file.
warn contains msg if {
	some [path, name] in services
	some rule, _ in svc(path, name)["x-policy-exempt"]
	msg := moved(path, name, rule)
}

warn contains msg if {
	some f in compose_files
	some name, rules in f.contents["x-policy-exempt"]
	is_object(rules)
	some rule, _ in rules
	msg := moved(f.path, name, rule)
}

moved(path, name, rule) := sprintf("%s: service %q: x-policy-exempt still excuses %s but is the old shape; run blueprint exception add override compose.%s --scope service:%s --reason <why> --expires <date> (or --adr <decision>); ask the owner in chat, then blueprint exception yes <id> --said <their-words>", [path, name, rule, rule, name])
