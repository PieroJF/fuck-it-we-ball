# FIWB 2 · Local verification, 2026-12-30

This record covers a local implementation based on FIWB `c2bbbb3`. It supersedes the earlier test claims
for the current version. It does not invalidate the preserved results of earlier versions.

## Evidence by scope

| Check | Observed |
| --- | --- |
| Original PowerShell validator on the old package with explicit local paths | 6 passed, 5 failed. Exit 1. The failures were the stale model fixture, two policy sentences, Windows-only locator and byte-identical installation assumption. |
| Python on Linux | 120 tests each on CPython 3.10.20, 3.12.3 and 3.13.13. The 3.12 run used pytest. The other two runs used unittest discovery. |
| Coverage of `scripts/` on CPython 3.12.3 | 85% combined statements and branches, including the unexecuted Windows backend in the denominator. |
| Graph property tests | 4,164 directed graphs of two, three or four labelled nodes without self-edges. Of the 4,096 four-node graphs, 543 were acyclic. Separate tests cover self-edges and malformed prerequisites. |
| Cross-process recovery | The test recovers a missing product receipt, an unrecorded bookkeeping commit and a lost simulated deployment receipt. A 503 and a 200 for a different version stay unverified. The correct 200 completes once, with one attempt and one effect. |
| PowerShell 7.6.10 | Portable 34/34. Direct and Generated profiles each 35/35. Offline runner self-test passed. The generated profile rejects a role-table mutation with intact JSON. |
| Shell and Python static checks | Bash syntax, ShellCheck, Ruff checks for import, syntax and selected correctness rules, and Python 3.10 grammar passed. |
| codex-env | Isolated translation, ordinary skill compatibility, installed plugin paths and organizer regressions passed. A synthetic second generation changed zero entries. |
| Actual Codex installation | The dual adapter, all five Superpowers invocations and seven sibling references resolved in the generated package. The installed profile was checked against the source. |

Run the [verification commands](README.md) to reproduce the local suites. The [regression map](regression-map.md)
links the 66 original audit cases to the checks and host obligations.

## What changed in interpretation

The same six readers from the audit examined the new contract, three from the source and three from its
generated equivalent. The follow-up used the eight original cases and four additional inputs. The readers
retained their previous conversation, so this is a qualitative consistency check, not a blinded trial or
a measurement of independent model providers.

| Decision | Earlier reading | Follow-up |
| --- | --- | --- |
| T1 depends on a T2–T3 cycle | Six chose T1 | All held the cycle and T1. |
| Six independent, fully specified units | Six chose SDD on a tie | All preferred Workflow if capable, otherwise sequential SDD. |
| Resume before GO | Six would start with reservations | All required GO. |
| Only derived blockage remains | Six would leave the task parked | All released it after the prerequisite was accepted. |
| Routine implementation with the example catalog | Two chose the floor and four chose the latest Sol | All chose the latest compatible Sol. |
| Production with blanket permission | Six parked | All continued to park. |
| No plan and no choices tool | Six displayed no list | All retained one direct question. |
| Clean local close without publication authority | Six would push | All kept it local. |

The four additional inputs covered a request to review the skill, two plausible open plans, a global rate
limit that a per-process map cannot meet, and an unconfirmed UDS assignment. The readers chose review only,
one source question, an architectural decision and the host's UDS conditions respectively.

## Boundaries

- No real deployment, remote publication, purchase, third-party message or live production lookup was used.
  The mock repository has a private file-only Git remote.
- The offline tests exercise local state transitions and synthetic decisions. No paid Claude or Codex CLI
  probe was launched. Actual review evidence, human authority and remote receipts must come from the host.
- Windows-native state locking and ACL handling were not executed on this Linux machine. PowerShell on Linux
  does not establish native Windows compatibility.
- The lock coordinates one local journal. It is not a distributed lock between arbitrary machines or clones.
- The source entry point SHA-256 is `02a18820ccd0b207212e1d4969ce0f1ac804fcd0fb83966a6d0e1cb4e1c9b0f5`.
  The public Python dispatcher SHA-256 is `167e8950230c0136f6f55d7ace256b53b5efe6a4fb5e8af8a187f9849a489d43`.
  Use the full verification manifest or the source checkout to identify all modules, not the runner hash alone.
