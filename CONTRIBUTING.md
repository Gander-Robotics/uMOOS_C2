# Contributing to uMOOS_C2

Contributions are welcome: bug reports, fixes, features and example
missions.

## Contribution terms

By submitting a contribution to this repository (a pull request, patch,
issue attachment or email), you agree to the following, modeled on the
MOOS-IvP Contributor Agreement:

1. **You keep the copyright** in your contribution.
2. **You grant Gander Robotics, Inc.** a worldwide, royalty-free,
   non-exclusive, perpetual and irrevocable license to use, copy, modify,
   distribute and sublicense your contribution, including under licenses
   other than the AGPL. You also grant a matching license under any patent
   claims you own that your contribution would infringe.
3. **You have the right to contribute it.** It is your original work, or you
   have permission to submit it. If your employer has rights in it, you have
   their permission, or they have agreed to these terms.
4. **It is provided as is**, without warranties.

Contributions to the MIT-licensed plugin files (`umoos_c2/dash_plugin.py`,
`umoos_c2/templates/dash_plugin/`, `src/dash_plugins/`) are also made under
the MIT License.

Plugins you write for your own use do not need to be contributed. They stay
yours, under any license you choose (see `LICENSE`).

## How to contribute

- Prefer a plugin over a change to uMOOS_C2 when a plugin can do the job
  (see `AGENTS.md`).
- Keep the `>>> SPDX-LICENSE >>>` header block on every source file, and add
  it to new ones.
- Build and run the tests before submitting:

  ```
  ./build.sh
  cd src/uMOOS_C2 && python -m pytest tests
  cd missions && python check_headless.py
  ```
- Keep pull requests small and focused, with a short description of what
  changed and how it was tested.
