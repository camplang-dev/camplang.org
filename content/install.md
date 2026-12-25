+++
title = "Install Camp"
description = "How to install Camp on Windows, Linux and macOS."
weight = 10
+++

# Install Camp

The install script finds the latest release for your computer, checks the
download against its checksum and installs Camp for your user only. It also
adds Camp to your path. Run it again to update.

## Linux and macOS

<div class="command-copy">
	<pre><code>curl -fsSL https://raw.githubusercontent.com/camplang-dev/fresh/master/install.sh | sh</code></pre>
	<button type="button" data-copy="curl -fsSL https://raw.githubusercontent.com/camplang-dev/fresh/master/install.sh | sh" aria-label="Copy command">
		<svg viewBox="0 0 24 24" aria-hidden="true"><rect x="9" y="9" width="10" height="10" rx="2"></rect><path d="M5 15V7a2 2 0 0 1 2-2h8"></path></svg>
	</button>
</div>

Camp goes into `~/.camp`. To leave your path as it is, or to install somewhere
else, pass options after `sh -s --`:

```sh
curl -fsSL https://raw.githubusercontent.com/camplang-dev/fresh/master/install.sh | sh -s -- --no-path --install-dir ~/tools/camp
```

## Windows

Open PowerShell, not as administrator, and run:

<div class="command-copy">
	<pre><code>irm https://raw.githubusercontent.com/camplang-dev/fresh/master/install.ps1 | iex</code></pre>
	<button type="button" data-copy="irm https://raw.githubusercontent.com/camplang-dev/fresh/master/install.ps1 | iex" aria-label="Copy command">
		<svg viewBox="0 0 24 24" aria-hidden="true"><rect x="9" y="9" width="10" height="10" rx="2"></rect><path d="M5 15V7a2 2 0 0 1 2-2h8"></path></svg>
	</button>
</div>

Camp goes into `%LOCALAPPDATA%\Camp`. To choose options, save the script and
run it with `-NoPath` or `-InstallDir`.

## Start a project

In a new terminal:

```sh
campc init hello
cd hello
campc run
campc test
```

This needs nothing but Camp. `campc help` lists the other commands. The
[language guide](/docs/language/) takes it from there.

## Build native programs

`campc run` and `campc test` need only Camp. To build a native program you also
need a C compiler:

- **Windows:** Visual Studio with its C++ tools. Camp finds them by itself. If
  Visual Studio 2026 is the only version you have, `campc` v0.16.1 builds
  without stack protection and says so.
- **Linux:** GCC and the C library's development files. On Debian and Ubuntu:

  ```sh
  sudo apt install build-essential
  ```

- **macOS:** Apple's command line tools:

  ```sh
  xcode-select --install
  ```

Then run:

```sh
campc build --target host
```

## Supported systems

| System | Builds | Needs |
| --- | --- | --- |
| Windows | x64 and x86 | |
| Linux | x64 and x86 | glibc 2.34 or later |
| macOS | x64 | macOS 15 or later |

On a Mac with Apple silicon, Camp runs through Rosetta. There is no native
arm64 build for any system yet. Alpine and other Linux systems that use musl
aren't supported yet either.

## Install by hand

Each release has an archive for every system, with its checksum, on the
[releases page](https://github.com/camplang-dev/fresh/releases). Unpack it
anywhere and add its `bin` folder to your path.

## Build from source

The compiler is written in Camp. You can build it with a released Camp, or
start from the C source that comes with each release, which needs only a C
compiler. [`BUILDING.md`](https://github.com/camplang-dev/fresh/blob/master/BUILDING.md)
explains both.
