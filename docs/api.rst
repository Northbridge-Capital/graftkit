API reference
=============

Generated from the docstrings and type annotations in ``src/``. Only the names on this page are
public and follow semantic versioning (while ``0.x``, a breaking change bumps the minor version
and is listed in the changelog); every other module is internal. ``tests/test_api_reference.py``
fails if a name in ``graftkit.__all__`` or ``graftkit.testing.__all__`` is missing.

.. currentmodule:: graftkit

Extensions
----------

A repository adds commands with an ``Extension``, declared as the one entry point in the
``graftkit.extensions`` group of its own ``pyproject.toml``
(``<project> = "<package>.graftkit:EXTENSION"``). The extension has no name; graftkit shows the
project's.

.. autosummary::
   :toctree: generated/
   :nosignatures:

   Extension
   Repo

Declaring commands
------------------

Re-exported from `cli-interview-kit <https://pypi.org/project/cli-interview-kit/>`_: how
commands, flags and interview questions are declared.

.. autosummary::
   :toctree: generated/
   :nosignatures:

   Command
   Example
   Option
   Interview
   Question
   Consent
   Invocation
   Console
   CliError
   non_empty
   when

Also re-exported, so an extension never imports cli-interview-kit itself: ``Interaction``
(who can be asked, passed to ``Consent.ask`` and to a question asked outside a run),
``ChoiceSource`` (the type of a function in ``Interview.choices``) and ``App`` (a standalone
program from commands, for a test that parses an extension's command line without running it).
For questions with their own value shapes: ``CustomKind`` (a question kind with its own flag
form and prompt), ``Validator`` (the type of a question's validation function), the ready-made
validators ``byte_size`` and ``whole_number``, and ``parse_kv`` (repeated ``KEY=VALUE`` values
into a dict).

.. autosummary::
   :toctree: generated/
   :nosignatures:

   Interaction
   ChoiceSource
   App
   CustomKind
   Validator
   byte_size
   parse_kv
   whole_number

.. currentmodule:: graftkit.testing

Testing
-------

Helpers for testing an extension, or the core. The pytest plugin, registered as ``graftkit``
wherever the package is installed, provides them as fixtures: ``graftkit_root(config)`` makes a
temporary root with the developer's ``GRAFTKIT_*`` variables and user config kept out,
``graftkit_run(root, *args, ...)`` is ``run``, ``fake_github`` is a fresh ``FakeGitHub`` and
``fake_git`` a fresh ``FakeGit``.

.. autosummary::
   :toctree: generated/
   :nosignatures:

   run
   Result
   make_root
   assert_conformant
   FakeGitHub
   FakeGit
   FakeClone
   PullRequest
   isolate
