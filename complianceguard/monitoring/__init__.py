"""UC2: continuous compliance monitoring and remediation (Phase 11, PRD UC2 P1).

A deterministic monitor replays weekly snapshots, rules detect events (evidence expiring or
expired, status drift, MFA-exemption violations), and agents investigate and draft tickets
for a human. Nothing is executed or sent: there is no ticket-creation or remediation tool.
"""
