# Compiler tab login policy

Tab authentication update: successful portal login binds a tab-held key to the server session. New tabs require login; refresh in the signed-in tab continues. Cookie-only compiler requests and independent compiler-cookie access are rejected. Server restart is required to load middleware changes. Restored/duplicated tabs can retain browser sessionStorage; strict detection of every browser close is not guaranteed. No reliance is placed on unreliable unload requests.

Validation: standalone project 15 tests passed; original project 8 tests passed against an isolated in-memory test database. Embedded bootstrap JavaScript passed Node syntax checking. Visual browser close/reopen testing remains pending.
