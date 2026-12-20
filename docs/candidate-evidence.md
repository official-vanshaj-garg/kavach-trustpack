# What ran offline

[Back to the project](../README.md) · [Run the demo](demo.md) · [GitHub Actions](https://github.com/official-vanshaj-garg/kavach-trustpack/actions/runs/50643305377)

This record covers the Windows recording-laptop test of [`b2e1eaf184e33e6c957e30b0de65441192cdf4c6`](https://github.com/official-vanshaj-garg/kavach-trustpack/tree/b2e1eaf184e33e6c957e30b0de65441192cdf4c6) on **20 December 2026**. Results apply to this source revision and its matching frontend artifact. Repeat the checks before attributing them to a later release.

## Build and regression

| Check | Observed result |
| --- | --- |
| [GitHub backend job](https://github.com/official-vanshaj-garg/kavach-trustpack/actions/runs/50643305377/job/156268180289) | Passed with real Cedar and SQLite |
| [GitHub frontend job](https://github.com/official-vanshaj-garg/kavach-trustpack/actions/runs/50643305377/job/156268179983) | TypeScript, frontend tests, production build and artifact upload passed |
| Local Python 3.12.13 | 432 tests passed. One existing Starlette TestClient deprecation warning. |
| Local frontend | 47 tests across five files, including 26 Field Utility cases. TypeScript and the Vite build passed. |
| Downloaded artifact | `frontend-dist` from run `50643305377`, artifact `17373535183`. Four production files. The [download instructions](demo.md#prebuilt-frontend) include the original ZIP checksum. |

The [workflow](../.github/workflows/release-check.yml) runs in CI. The physical disconnect and browser observations below come from a separate local run. The [earlier integration report](results.md) describes a different revision.

<details>
<summary>Regression commands and selected local output</summary>

With the locked Python environment active and the verified Cedar executable configured, run from the root.

```bash
python -B -m pytest backend/tests -q -p no:cacheprovider --tb=short
```

From `frontend/` with locked dependencies installed, run the following.

```bash
npm run typecheck
npm test
npm run build
```

Selected lines from the Windows run, with exit codes recorded by the runner.

```text
cedar-policy-cli 4.16.0
432 passed, 1 warning in 53.08s
typecheck=0
 Test Files  5 passed (5)
      Tests  47 passed (47)
test=0
✓ 1611 modules transformed.
✓ built in 5.71s
build=0
```

</details>

## How the disconnect was checked

A first attempt was excluded because Wi-Fi reconnected during the run. The repeat used actual Windows network disconnection, with Ethernet already disconnected. No browser offline emulation was used.

| Local time (IST) | Observation |
| --- | --- |
| 20:56:49.647 | Windows WLAN event 8003 recorded disconnection. |
| 20:56:51.740 | Before FastAPI startup, Wi-Fi and Ethernet were disconnected. No connected interface had an IPv4 or IPv6 default route. |
| 20:56:54.586–20:57:19.054 | All ten in-run samples recorded the same disconnected state. |
| 20:57:20.829 | Both server runs had ended. The adapter and route checks still passed. |
| 20:57:21.658 | Windows WLAN event 8001 confirmed reconnection. |

The run used one production FastAPI worker, real Cedar CLI 4.16.0, temporary local accounts, SQLite and freshly signed fictional fixtures. A separate preview was already using port 8000. The isolated test browser kept the approved origin `http://127.0.0.1:8000` and mapped its connection to loopback port 18081. The application’s Host and Origin checks were unchanged. For a normal installation, use port 8000.

Chrome 159 observed **82 requests from the test page**, all to loopback. There were zero external page requests, page exceptions, unexpected HTTP statuses or unexpected console errors. These observations cover the test page only. The service indicator reports local readiness and cannot measure connectivity.

## What the two accounts demonstrated

- **Custodian.** Winter v1 and v2 were accepted. A changed v3 failed signature verification. Replaying v1 failed the version check. Repeating the identical v2 left the active edition intact.
- **Reader.** Cedar denied the import with a corresponding audit record. A reviewer-only training marker was visible to the custodian and produced no authorized evidence for the reader. See the [policy](../backend/policies/policy.cedar) and [protected-route tests](../backend/tests/integration/test_i6_workspace.py).
- **Source fidelity.** The checklist search returned citation C1 at the end-exclusive range `[0, 141)`. The excerpt matched the signed document. The [phone-width receipt](assets/receipt-phone.png) shows a different search for clothing. Citation IDs restart for each request.
- **State changes.** Knowledge Watch flagged the missing edition after the update. A linked note withheld the unavailable source. Notes, account isolation, checklist reset and Home at six widths per role were exercised. Restart rejected the old session and preserved the signed v2 collection.
- **Screenshots.** [Home](assets/home.png), [TrustLens](assets/trustlens.png) and the receipt are losslessly compressed Chrome captures from this run. The narrow layout is a browser viewport on the laptop.

<details>
<summary>Selected original observations from the successful walkthrough</summary>

```text
2026-12-20T20:56:51.740+05:30 Before starting server Wi-Fi Disconnected Ethernet Disconnected IPv4/IPv6 defaults on connected links 0 0 total table entries 1 1
real reader 403 [('ImportPack', 'denied', 'POLICY_DENIED')]
winter-public-v1 201 ACCEPTED
winter-public-v2 201 ACCEPTED
tampered-v3 422 BAD_SIGNATURE
winter-public-v1 409 VERSION_ROLLBACK
winter-public-v2 200 ALREADY_INSTALLED
reviewer-training-v1 201 ACCEPTED
Exact signed v2 slice verified C1 checklist 0 141 sources
Chrome 159.0.8154.112 {"pageErrors":0,"consoleErrors":0,"external":0,"bad":[],"requests":82}
2026-12-20T20:57:18.021+05:30 After restart old session 401, new login 200, same v2 collection and signed checklist readable
2026-12-20T20:57:20.829+05:30 After both server runs Wi-Fi Disconnected Ethernet Disconnected IPv4/IPv6 defaults on connected links 0 0 total table entries 1 1
In-run samples 10 failed samples 0
2026-12-20T20:57:24.823+05:30 Restored original connection Wi-Fi Connected Ethernet Disconnected IPv4/IPv6 defaults on connected links 1 1 total table entries 1 1
```

</details>

## Reproducing the result

Follow the [walkthrough](demo.md#recording-plan) with one matched fixture set. Record the source SHA and asset digest, start the server after disconnecting and check the network adapters throughout. Include a full server restart and a fresh login. For the reader denial, inspect the protected API tests or the actual authorization record. The frontend hiding reviewer controls is insufficient evidence on its own.

These checks demonstrate specific behavior under the tested conditions. They do not establish certification, production security or the factual accuracy of a signed document. See [trust boundaries](demo.md#trust-boundaries).
