# AmbitGraph

**You don't understand your own product!**

**You can't keep up with the amount of code!**

One command, and you do. Deterministic. No tokens.

AmbitGraph draws your whole repo as a visual interactive map & library and gives them to you. It needs Python on your machine, never in your project. Free, no account, no API key, and it works with no network connection.

Python 3.11 or newer.

## Install and run

```
pip install ambitgraph
python -m ambitgraph map <folder>
```

`ambit map <folder>` does the same when your Python scripts folder is on your PATH.

The command gives your terminal back and the map keeps serving. Stop it with `python -m ambitgraph map <folder> --stop`.

Start `python -m ambitgraph` from outside the folder you map, for example from its parent. Started inside it, Python first looks there for the modules the tool imports, so a file named like one of them, `json.py` say, would run instead. `ambit map` does not add that folder itself.

Your codebase is displayed in your browser as local webpages.

AmbitGraph itself writes nothing into the folder you map. Git, which it asks for the file list, can still start a program your repository's own git settings name (DATA-FLOW.md, first section).

## Update

```
pip install --upgrade ambitgraph
```

`python -m ambitgraph --version` (or `ambit --version`) prints the version you have.

Updating the tool is not the same as refreshing a map: after your code changes, just run `python -m ambitgraph map <folder>` again.

## The cockpit

`ambit cockpit --runs <dir>` builds the Cockpit, a static dashboard page over a folder of scan runs. When a `portal.json` (in `<dir>`, or named with `--portal`) points its `urcode_root` at a map's output folder, the page also gains an UrCode tab: that map's Graph, Design, Library and whole map on one screen.

The gate that IDE assistants query before they generate code (`ambit gate serve`) is set up in QUICKSTART.md, section 6.

## A GRAPH

Modules, Classes, Imports, Calls, DB Tables, anything in your code mapped on its connections.

## An Indexed and Searchable LIBRARY

Understand what you have, what it does, and what it means.

Understand your own codebase in a way you never have. Simple, visual, and if you want more you can ask your agent what the hell it just did. A vibe coder can finally see how their code works. A senior can see at a glance when something has got too complicated.

## Your machine

The map is served on your machine's loopback address, which only this machine can reach, though any user or program on it can open the map. AmbitGraph sends it nowhere itself. DATA-FLOW.md, first section, lists what can still reach another machine, among them a program your repository's git settings name. The map and your code belong to you.

## No AI

No AI is required. The map is plain reading of your code.

No model runs, no tokens burn, no key exists. If you want more than the map, your own assistant can work on top of it, on your own subscription, with whatever model you already pay for. It then reads your files and sends them to that model's provider; DATA-FLOW.md says what each step gives it. Optional, always, and the map is finished without it.

## In this version

Search finds a file by any part of its path, and functions and tables by name.
The Library groups every file the scan read into families. The Graph draws one
file and everything one hop from it, and every row in the Library opens it.

A file below a folder named `scripts`, `bin` or `tools` is in the Scripts
family, unless a rule read before the Scripts rule claims it: the tests rule is
one, so `scripts/test_login.py` is not in Scripts. If your scripts live in a
folder of another name, list that name under `script_dirs` in a config you pass
with `--config`, for example `{"script_dirs": ["lantern"]}`: a listed name acts
as a built-in one. With `ambit map`, the config you pass is used in place of
the one the map writes for itself, `ambitgraph-map.config.json` in the map's
output folder, so copy that file and add the key to the copy.

Search does not find routes. No drawn connection is explained: nothing on the
page says what a link between two files is for. There are no written
explanation pages.
