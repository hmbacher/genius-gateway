#   ESP32 SvelteKit --
#
#   A simple, secure and extensible framework for IoT projects for ESP32 platforms
#   with responsive Sveltekit front-end built with TailwindCSS and DaisyUI.
#   https://github.com/theelims/ESP32-sveltekit
#
#   Copyright (C) 2018 - 2023 rjwats
#   Copyright (C) 2023 - 2024 theelims
#   Copyright (C) 2023 Maxtrium B.V. [ code available under dual license ]
#   Copyright (C) 2024 runeharlyk
#   Copyright (C) 2026 hmbacher
#
#   All Rights Reserved. This software may be modified and distributed under
#   the terms of the LGPL v3 license. See the LICENSE file for details.

from pathlib import Path
from shutil import copytree, rmtree, copyfileobj
from os.path import exists, getmtime
import os
import sys
import gzip
import mimetypes
import glob
from datetime import datetime

# Import shared prebuild utilities
from prebuild_utils import is_build_task

# Check if this script should run
if not is_build_task(['build', 'upload', 'buildfs', 'erase_upload']):
    # Skip script execution for all other tasks
    print("Skipping interface build for non-build task.")
    sys.exit(0)

Import("env")

project_dir = env["PROJECT_DIR"]
buildFlags = env.ParseFlags(env["BUILD_FLAGS"])

interface_dir = project_dir + "/interface"
output_file = project_dir + "/lib/framework/WWWData.h"
source_www_dir = interface_dir + "/src"
build_dir = interface_dir + "/build"
filesystem_dir = project_dir + "/data/www"


# What the embedded interface is built from, besides the sources in src/: the fonts of the PDF
# report, the scripts that stage and stamp files, and the configuration of the build. A change
# there alone - the reduced fonts in pdf-fonts/ were the case - left the old interface in the
# firmware without a word.
other_inputs = ["pdf-fonts", "scripts", "package.json", "vite.config.ts", "svelte.config.js",
                "vite-plugin-app-version.ts", "vite-plugin-littlefs.ts"]


def find_latest_timestamp_for_app():
    files = glob.glob(f"{source_www_dir}/**/*", recursive=True)
    for name in other_inputs:
        path = f"{interface_dir}/{name}"
        files += glob.glob(f"{path}/**/*", recursive=True) if os.path.isdir(path) else [path] if exists(path) else []
    return max(getmtime(f) for f in files)


def output_file_has_app():
    # A WWWData.h without the index.html route is a stub left behind by a
    # failed or interrupted interface build. Its mtime is newer than every
    # source file, so the timestamp check alone would keep it forever and
    # every following firmware build would ship without a web UI (the device
    # then answers every URI with PsychicHttp's "That URI does not exist.").
    try:
        return 'handler("/index.html"' in Path(output_file).read_text(errors="ignore")
    except OSError:
        return False


def embedded_app_version():
    # AppVersion.h is written by the interface build: "<version>-<time of the build>". It names the
    # version the interface in WWWData.h was built for.
    try:
        text = Path(project_dir + "/lib/framework/AppVersion.h").read_text(errors="ignore")
    except OSError:
        return None
    for line in text.splitlines():
        if "APP_VERSION_FULL" in line and '"' in line:
            return line.split('"')[1].split("-")[0]
    return None


def should_regenerate_output_file():
    if not flag_exists("EMBED_WWW") or not exists(output_file):
        return True
    if not output_file_has_app():
        print("WWWData.h contains no embedded interface (previous interface build failed?), regenerating")
        return True
    # A new version number changes no source file of the interface, so the timestamp check below
    # would keep the old build: the firmware then says the new version, its web interface and the
    # app_version event the old one.
    if embedded_app_version() != get_app_version():
        print(f"Interface was built for version {embedded_app_version()}, the firmware is {get_app_version()}: regenerating")
        return True
    last_source_change = find_latest_timestamp_for_app()
    last_build = getmtime(output_file)

    print(
        f"Newest file: {datetime.fromtimestamp(last_source_change)}, output file: {datetime.fromtimestamp(last_build)}"
    )

    return last_build < last_source_change


def gzip_file(file):
    with open(file, 'rb') as f_in:
        with gzip.open(file + '.gz', 'wb') as f_out:
            copyfileobj(f_in, f_out)
    os.remove(file)


def flag_exists(flag):
    for define in buildFlags.get("CPPDEFINES"):
        if (define == flag or (isinstance(define, list) and define[0] == flag)):
            return True
    return False


def abort_build(message):
    # Never leave a half-baked WWWData.h behind: drop it so the next build
    # starts the interface build again instead of trusting its timestamp.
    if exists(output_file):
        os.remove(output_file)
    print(f"Error: {message}", file=sys.stderr)
    env.Exit(1)


def execute_or_abort(command):
    if env.Execute(command) != 0:
        abort_build(f"interface build step failed: '{command}'")


def get_package_manager():
    if exists(os.path.join(interface_dir, "pnpm-lock.yaml")):
        return "pnpm"
    if exists(os.path.join(interface_dir, "yarn.lock")):
        return "yarn"
    else:
        return "npm"


def get_app_version():
    for define in buildFlags.get("CPPDEFINES"):
        if isinstance(define, list) and define[0] == "APP_VERSION":
            return str(define[1]).strip('"')
    return "0.0.0"


def build_webapp():
    package_manager = get_package_manager()
    print(f"Building interface with {package_manager}")
    # @sveltejs/adapter-static only cleans the files it emits, so a previous
    # build with a different bundle naming scheme (e.g. before/after toggling
    # kit.output.bundleStrategy or upgrading Vite) leaves stale .js orphans
    # in build/_app/immutable that build_progmem() then blindly embeds into
    # WWWData.h -- silently inflating the firmware by ~1 MB per orphan. Wipe
    # build/ first so every rebuild starts clean. Do NOT wipe .svelte-kit/ --
    # it's metadata SvelteKit regenerates on demand and tsconfig.json extends
    # from it, so wiping it produces a noisy "cannot find base config" warning
    # until svelte-kit sync re-creates it mid-build.
    if exists(build_dir):
        rmtree(build_dir)
    os.chdir(interface_dir)
    execute_or_abort(f"{package_manager} install")
    # Pass APP_VERSION to the Vite plugin so it can stamp the combined
    # APP_VERSION_FULL into version.ts (frontend) and AppVersion.h (firmware).
    os.environ["APP_VERSION"] = get_app_version()
    # Tell vite-plugin-littlefs to keep Rollup's content hashes when the bundle
    # is going into PROGMEM - there is no 32-char filename limit there, and the
    # firmware's "Cache-Control: immutable" header on /_app/immutable/* is only
    # safe when filenames actually change with their contents.
    if flag_exists("EMBED_WWW"):
        os.environ["EMBED_WWW"] = "1"
    print(f"Building with APP_VERSION={os.environ['APP_VERSION']}")
    execute_or_abort(f"{package_manager} run build")
    os.chdir("..")
    if not exists(os.path.join(build_dir, "index.html")):
        abort_build(f"interface build produced no {build_dir}/index.html")


def embed_webapp():
    if flag_exists("EMBED_WWW"):
        print("Converting interface to PROGMEM")
        build_progmem()
        return
    add_app_to_filesystem()


def build_progmem():
    mimetypes.init()
    # Write to a temp file and swap it in at the end, so an interrupted
    # conversion never leaves a truncated WWWData.h with a fresh mtime.
    tmp_file = output_file + ".tmp"
    with open(tmp_file, "w") as progmem:
        progmem.write("#include <functional>\n")
        progmem.write("#include <Arduino.h>\n")

        assetMap = {}

        for idx, path in enumerate(Path(build_dir).rglob("*.*")):
            asset_path = path.relative_to(build_dir).as_posix()
            asset_mime = (
                mimetypes.guess_type(asset_path)[0] or "application/octet-stream"
            )
            print(f"Converting {asset_path}")

            asset_var = f"ESP_SVELTEKIT_DATA_{idx}"
            progmem.write(f"// {asset_path}\n")
            progmem.write(f"const uint8_t {asset_var}[] = {{\n\t")
            file_data = gzip.compress(path.read_bytes())

            for i, byte in enumerate(file_data):
                if i and not (i % 16):
                    progmem.write("\n\t")
                progmem.write(f"0x{byte:02X},")

            progmem.write("\n};\n\n")
            assetMap[asset_path] = {
                "name": asset_var,
                "mime": asset_mime,
                "size": len(file_data),
            }

        progmem.write(
            "typedef std::function<void(const String& uri, const String& contentType, const uint8_t * content, size_t len)> RouteRegistrationHandler;\n\n"
        )
        progmem.write("class WWWData {\n")
        progmem.write("\tpublic:\n")
        progmem.write(
            "\t\tstatic void registerRoutes(RouteRegistrationHandler handler) {\n"
        )

        for asset_path, asset in assetMap.items():
            progmem.write(
                f'\t\t\thandler("/{asset_path}", "{asset["mime"]}", {asset["name"]}, {asset["size"]});\n'
            )

        progmem.write("\t\t}\n")
        progmem.write("};\n\n")

    os.replace(tmp_file, output_file)


def add_app_to_filesystem():
    build_path = Path(build_dir)
    www_path = Path(filesystem_dir)
    if www_path.exists() and www_path.is_dir():
        rmtree(www_path)
    print("Copying and compress interface to data directory")
    copytree(build_path, www_path)
    for current_path, _, files in os.walk(www_path):
        for file in files:
            gzip_file(os.path.join(current_path, file))
    if ("upload" in BUILD_TARGETS):
        print("Build LittleFS file system image and upload to ESP32")
        env.Execute("pio run --target uploadfs")


print("running: build_interface.py")
if should_regenerate_output_file():
    build_webapp()
    embed_webapp()
