# IIS staging adapter: manual verification on a Windows host

`IISStagingAdapter` (`scripts/adapters/iis.py`) deploys by re-pointing an IIS site's
**physical path** to a release folder and recycling its application pool; rollback points the
site back to the previous folder. Verification is the same HTTP `/health` check as for every
adapter. CI has no IIS, so the adapter is unit tested with a fake command runner
(`tests/unit/test_adapters.py`), and the real round trip is a manual, opt-in test.

**Status: the real-IIS path has not been run by the author of this code** (no Windows host was
available). The steps below are how to verify it.

## 1. Prerequisites

* Windows 10/11 or Windows Server with IIS and the **IIS Management Scripts and Tools**
  feature (provides the `WebAdministration` PowerShell module).
* An elevated PowerShell (changing a site's physical path needs administrator rights).
* Python 3.9+ and this repository with its virtual environment.
* The sample application packaged so IIS can serve `/health` (for example behind the
  HttpPlatformHandler or ASP.NET Core Module running `uvicorn sample_app.main:app`), **or**
  any test site whose `/health` returns `{"status": "UP", "version": "<folder name>"}`.

## 2. Create the staging site and two releases

```powershell
Import-Module WebAdministration
New-Item -ItemType Directory C:\inetpub\staging\releases\v1, C:\inetpub\staging\releases\v2
# Put the application (or a static health.json-backed test app) in both folders, each
# reporting its own folder name as the version.
New-WebAppPool -Name BitsPool
New-Website -Name BitsStaging -Port 8081 -PhysicalPath C:\inetpub\staging\releases\v1 `
  -ApplicationPool BitsPool
Invoke-RestMethod http://localhost:8081/health      # expect version v1
```

## 3. Configure and deploy

```powershell
$env:DEPLOY_ADAPTER    = "iis"
$env:IIS_SITE_NAME     = "BitsStaging"
$env:IIS_APP_POOL      = "BitsPool"
$env:IIS_RELEASES_ROOT = "C:\inetpub\staging\releases"
$env:IIS_STATE_FILE    = "data\iis_previous_path.txt"

.venv\Scripts\python.exe scripts\deploy.py deploy --version v2 --url http://localhost:8081
# expect exit code 0 and "Deployment successful: v2"
(Get-Item IIS:\Sites\BitsStaging).physicalPath      # C:\inetpub\staging\releases\v2

.venv\Scripts\python.exe scripts\deploy.py rollback --url http://localhost:8081
# expect "Rollback verified: status UP, version v1"
```

## 4. Verify the automatic rollback

Create `C:\inetpub\staging\releases\v3-fault-crash` with a build whose `/health` fails (or use
the sample app's fault versions), then:

```powershell
.venv\Scripts\python.exe scripts\deploy.py deploy --version v3-fault-crash --url http://localhost:8081
echo $LASTEXITCODE        # 1: verification failed, rollback succeeded
(Get-Item IIS:\Sites\BitsStaging).physicalPath      # back on the previous release
```

## 5. Run the opt-in test

```powershell
$env:RUN_IIS_TESTS = "1"
$env:IIS_STAGING_URL = "http://localhost:8081"
.venv\Scripts\python.exe -m pytest -m iis -v
```

## Troubleshooting

* `Import-Module WebAdministration` fails: install *IIS Management Scripts and Tools*.
* `Access is denied`: run PowerShell (or the Jenkins agent service) as an administrator.
* Verification fails right after the switch: the app pool may need longer to start; raise
  `VERIFY_RETRIES` / `VERIFY_BACKOFF`.
