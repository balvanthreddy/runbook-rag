---
title: TLS Certificate Expiry Response
service: ingress
owner: platform-team
severity: high
---

# TLS Certificate Expiry Response

Browsers hard-fail on expired certificates; there is no graceful
degradation. The `CertificateExpirySoon` alert fires at 21 days and pages
at 7 days. If you are reading this because production traffic is failing,
skip to "Emergency re-issue".

## Diagnose

Check what the endpoint is actually serving (not what you think it serves):

```bash
echo | openssl s_client -servername app.example.com -connect app.example.com:443 2>/dev/null \
  | openssl x509 -noout -subject -issuer -enddate
```

For cert-manager managed certificates, inspect the resources:

```bash
kubectl get certificate -A
kubectl describe certificate <name> -n <ns>
kubectl get certificaterequest -n <ns> --sort-by=.metadata.creationTimestamp
```

`READY: False` with `DoesNotExist` on the secret means issuance never
completed; look at the CertificateRequest events for the ACME failure.

## Common failure modes

- **ACME HTTP-01 challenge unreachable.** The solver ingress needs to be
  reachable from the internet on port 80. Check that the WAF or a
  `deny-all` NetworkPolicy is not blocking `/.well-known/acme-challenge/`.
- **DNS-01 challenge stuck.** The Route53 credentials used by cert-manager
  may have expired or lost the `route53:ChangeResourceRecordSets`
  permission. Check the cert-manager pod logs.
- **Rate-limited by Let's Encrypt.** 5 duplicate certificates per week per
  exact domain set. If hit, add a subdomain to change the set, or wait.
  The staging issuer is exempt — use it to verify the pipeline first.
- **Renewal succeeded but the pod did not reload.** NGINX ingress picks up
  secret changes automatically; custom apps mounting the secret usually do
  not. Restart the consumer deployment.

## Emergency re-issue

```bash
kubectl delete certificaterequest -n <ns> -l cert-manager.io/certificate-name=<name>
cmctl renew <name> -n <ns>          # or: kubectl annotate certificate <name> cert-manager.io/issue-temporary-certificate="true"
kubectl get certificate <name> -n <ns> -w
```

If cert-manager itself is broken and traffic is down, buy time with a
manually issued certificate placed directly into the TLS secret, then fix
the automation. Record the manual action in the incident timeline —
manual secrets that outlive the incident become next quarter's outage.

## Prevention

Renewal should never be a human task. If this runbook was used for
anything other than a novel failure mode, file a post-incident action to
fix the automation, and check that expiry monitoring covers **every**
public endpoint, including the ones terminating TLS at the load balancer.
