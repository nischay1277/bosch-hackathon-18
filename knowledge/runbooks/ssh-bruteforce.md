# RB-SSH-BRUTEFORCE: SSH brute-force login attempts
datasets: openssh
signals: failed password, authentication failure, too many authentication failures, invalid user, max retries, repeated failed login, pam authentication failure, user unknown

## Actions
- SSH-1 | Block the top offending source IPs at the firewall for 24 h (fail2ban or iptables) | impact: stops the current attack wave from those sources | risk: low; a shared NAT address may also block real users
- SSH-2 | Disable password login and allow keys only (PasswordAuthentication no) | impact: password guessing can no longer succeed | risk: medium; users without keys lose access until they add one
- SSH-3 | Lower MaxAuthTries to 3 and add LoginGraceTime 30 | impact: fewer guesses per connection | risk: low
- SSH-4 | Check the auth log for any "Accepted password" from the same IPs | impact: tells you whether an attempt succeeded | risk: none (read only)

## Confidence notes
Applies when failures come from few IPs at a high rate. Many IPs at a low rate is a distributed attack: SSH-1 helps less.
