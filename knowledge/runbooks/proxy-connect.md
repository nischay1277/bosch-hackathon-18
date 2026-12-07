# RB-PROXY: clients cannot connect through the proxy
datasets: proxifier
signals: could not connect to proxy, could not connect through proxy, connection request was canceled, proxy connection error, error, timed out

## Actions
- PX-1 | Check that the proxy server is reachable from the client (ping / port test) | impact: separates proxy outage from client problems | risk: none (read only)
- PX-2 | Check which applications fail and whether they share one proxy rule | impact: finds a broken rule | risk: none (read only)
- PX-3 | Switch the failing rule to a backup proxy or direct connection for the affected hosts | impact: restores traffic | risk: medium; traffic may bypass inspection

## Confidence notes
A few cancelled requests happen when the user closes an app. Act on bursts across many hosts.
