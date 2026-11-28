# SPEC-V02-DEBUG-WORKER-PERM — Worker socket directory ownership

Baseline `53f9cc863f7c9a7ec1bd76290b5a4084971902f0` on `phase3/completion`. Arvan access was read-only.

## Journal evidence and diagnosis

At 17:42:00 UTC on 2026-11-28 the previous Worker was stopping. Its log emitted `closed` and then `PermissionError` at 17:42:01. At 17:42:05 the next start's readiness process, running as `rag-arvan-api` (UID 992, GID 983), exited immediately with `PRIVATE_READINESS_FAILED target=worker`. The service manager then terminated the new main process with status 143. The same exception class appeared during the next stop at 17:43:21. The journal contains no traceback, exception filename, errno or line for these events.

The deployment bug addressed here is conflicting ownership of `/run/rag-arvan-worker`. The root launcher unit declares `RuntimeDirectory=rag-arvan-worker` and manually delegates that same directory to the non-root container user. The [systemd 255 ownership rules](https://www.freedesktop.org/software/systemd/man/255/systemd.exec.html#RuntimeDirectory=) can reassign a managed directory to the unit identity during execution of its commands. The new post-start readiness process drops to UID 992 and requires permission to traverse that directory before it can check `retrieval.sock`. The same mount is `/ipc` inside the Worker. Candidate denial sites are readiness `path.lstat()` at `infra/arvan-staging/wait-private-ready.py:14` and Worker socket bind or shutdown unlink at `infra/nb23-v4/worker.py:121,125`. In particular, the journal ties the visible Python `PermissionError` to the stopping process. The precise historical syscall remains unconfirmed. The rolled-back directory and socket were both observed owned by 992:983, mode 0700.

## Correction and regression

`deploy-arvan.sh` renders the worker unit with an explicit pre-start directory provisioner that sets owner/group to `rag-arvan-api` and mode 0700. The installed unit no longer asks systemd to manage ownership of this directory. Socket cleanup before start and the existing readiness hook remain. The directory stays below ephemeral `/run`. No root container, access widening, or TLS policy change is introduced. The Worker now reports errno plus the final code frame basename and line on future permission failures, while omitting filenames from the exception, input data, and exception text.

The regression renders the actual tracked template, checks the provisioner and the retained readiness hook, reproduces denied socket bind in a non-searchable directory and confirms bind succeeds after private ownership/mode provisioning. It ran with `python3 -B -m unittest discover -s tests/phase3/foundation -p 'test_arvan_worker_socket_permissions.py' -v`. Bash syntax and `git diff --check` passed. A third deployment must use a Worker image containing the updated `worker.py` and verify the installed unit and actual readiness.
