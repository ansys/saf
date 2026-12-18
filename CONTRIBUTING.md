# Contribute

Overall guidance on contributing to a PyAnsys library appears in the
[Contributing] topic in the *PyAnsys developer's guide*. Ensure that you
are thoroughly familiar with this guide before attempting to contribute to
this project.

[Contributing]: https://dev.docs.pyansys.com/how-to/contributing.html

## Testing GLOW with local HPS Lite

Use the workspace Python 3.12 environment and an `ansys-hps-client` version
that supports API keys (the locked 0.13.0 client does not). With HPS Lite and
its local evaluator already running, from the repository root in PowerShell:

```powershell
$env:GLOW_HPS_HOST = "http://127.0.0.1"
$env:GLOW_HPS_PORT = "60551"
$env:GLOW_HPS_API_KEY = [System.Net.NetworkCredential]::new("", (Read-Host "HPS API key" -AsSecureString)).Password
.\.venv\Scripts\python.exe -m pytest packages\glow-engine\tests\integration\test_pim_hps.py -m use_hps --ext-hps --ext-hps-scaler --register-local-hps-python -n 0
Remove-Item Env:\GLOW_HPS_API_KEY
```

The opt-in fixture temporarily adds this Python to the one evaluator whose
hostname matches the local machine. It refuses to overwrite a registered Python
of the same version. Run only one such test session at a time: evaluator
configuration is shared, and abrupt termination can prevent cleanup. Check the
evaluator configuration afterward if the test process is interrupted.
