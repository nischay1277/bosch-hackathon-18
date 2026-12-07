# RB-SSH-DNS-MISMATCH: reverse DNS does not match ("possible break-in attempt")
datasets: openssh
signals: possible break-in attempt, reverse mapping checking getaddrinfo, address maps to, does not map back

## Actions
- DNS-1 | List the source IPs whose reverse DNS fails and compare them with the brute-force sources | impact: shows if it is the same attacker | risk: none (read only)
- DNS-2 | Set UseDNS no in sshd_config if the warnings come from legitimate hosts with broken DNS | impact: removes noise and login delays | risk: low
- DNS-3 | Add the confirmed hostile IPs to the firewall block list | impact: stops the source | risk: low

## Confidence notes
On its own this message is often harmless (broken DNS). It matters when it appears with failed logins.
