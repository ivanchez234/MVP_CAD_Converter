#!/usr/bin/env python3
"""Run the native recognizer and publish only a validated standard scene."""
import argparse
import json
import os
import re
import shutil
import time
from pathlib import Path
import subprocess
import sys
import tempfile
from geouned_backend import GeounedFallback


def windows_runtime_environment(script):
    """Read Conan's .bat activation, then launch the recognizer directly.

    Input/output filenames never pass through cmd.exe. Only the fixed activation
    script path is used by cmd. /u returns environment text in UTF-16LE.
    """
    script = str(script.resolve())
    if any(c in script for c in ('"', '%', '\r', '\n')):
        raise OSError("Move the add-on to a Windows path without percent signs or quotes")
    command = 'call "' + script + '" >nul && set'
    capture = subprocess.run(
        [os.environ.get("COMSPEC", "cmd.exe"), "/d", "/u", "/s", "/c", command],
        capture_output=True)
    if capture.returncode:
        raise OSError("Cannot activate Conan runtime: "
                      + capture.stderr.decode("utf-16-le", errors="replace"))
    environment = {k.upper(): v for k, v in os.environ.items()}
    for line in capture.stdout.decode("utf-16-le", errors="strict").splitlines():
        key, separator, value = line.partition("=")
        if separator and key and not key.startswith("="):
            environment[key.upper()] = value
    return environment



def generate_project(program, scene, destination):
    bundled = Path(__file__).resolve().parent.parent / 'generator' / 'python'
    executable = shutil.which(str(Path(program).expanduser()))
    environment = None
    if program == 'mcscene' and (bundled / 'mcscene' / '__main__.py').is_file():
        if sys.version_info < (3, 11):
            raise OSError('Для встроенного mcscene нужен системный Python 3.11 или новее.')
        environment = dict(os.environ)
        environment['PYTHONDONTWRITEBYTECODE'] = '1'
        paths = [str(bundled)]
        if environment.get('PYTHONPATH'):
            paths.append(environment['PYTHONPATH'])
        environment['PYTHONPATH'] = os.pathsep.join(paths)
        prefix = [sys.executable, '-m', 'mcscene']
        print('Используется встроенный mcscene из generator/.', flush=True)
    elif executable:
        prefix = [executable]
    else:
        raise OSError('JSON сохранён, но mcscene не найден: ' + program
                      + '. Укажи путь в окне «Сцена и источник».')
    # Read the installed tool's public CLI, rather than guessing its output flag.
    help_result = subprocess.run(prefix + ['generate', '--help'], capture_output=True, text=True, env=environment)
    help_text = help_result.stdout + help_result.stderr
    if help_result.returncode:
        raise OSError('mcscene generate --help завершился с ошибкой: ' + help_text)
    flag = next((option for option in ('--output-dir', '--out-dir', '--out', '--output', '-o')
                 if re.search(r'(?<![\w-])' + re.escape(option) + r'(?![\w-])', help_text)), None)
    if flag is None:
        raise OSError('Не удалось определить параметр папки из mcscene generate --help:\n' + help_text)
    destination = Path(destination).resolve()
    command = prefix + ['generate', str(scene), flag, str(destination)]
    # The marker is the generator's ownership boundary. Never force generation
    # into a directory which it has not previously created.
    if (destination / '.mcscene').is_file():
        if not re.search(r'(?<![\w-])--force(?![\w-])', help_text):
            raise OSError('Установленный mcscene не поддерживает повторную генерацию --force.')
        command.append('--force')
    print('Запуск mcscene: ' + repr(command), flush=True)
    result = subprocess.run(command, env=environment)
    if result.returncode:
        raise OSError('mcscene generate завершился с кодом ' + str(result.returncode)
                      + '. JSON сохранён: ' + str(scene)
                      + '. Для папки с чужими файлами выбери другой каталог экспорта.')
    print('Проект Geant4: ' + str(destination))

def main():
    package = Path(__file__).resolve().parent
    addon = package.parent
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=addon / "exchange/scene.json")
    parser.add_argument("--output", type=Path, default=addon / "geant4_scene.json")
    parser.add_argument("--default-material", default="")
    parser.add_argument("--generate-dir", type=Path, help="Generate a Geant4 project after exporting JSON")
    parser.add_argument("--mcscene", default="mcscene", help="Path to the mcscene executable")
    parser.add_argument("--freecad-python", default="", help="FreeCAD Python executable or official Linux AppImage for GEOUNED")
    parser.add_argument("--no-geouned", action="store_true", help="Disable GEOUNED decomposition fallback")
    parser.add_argument("--decomposition-timeout", type=float, default=300, help="GEOUNED worker timeout in seconds")
    parser.add_argument("--dry-run", action="store_true", help="Validate inputs/build checks and print plan without running")
    parser.add_argument("--strict", action="store_true", help="Enable strict validation where supported")
    parser.add_argument("--report", type=Path, help="Write JSON report file")
    args = parser.parse_args()
    if not 0 < args.decomposition_timeout < float('inf'):
        parser.error("--decomposition-timeout must be finite and positive")
    source, output = args.input.resolve(), args.output.resolve()
    if source == output:
        parser.error("Input and output paths must differ")
    output.parent.mkdir(parents=True, exist_ok=True)
    executable = package / ("build/recognizer.exe" if os.name == "nt" else "build/recognizer")
    if os.name == "nt" and not executable.is_file():
        executable = package / "build/Release/recognizer.exe"
    environment = package / ("build/conanrun.bat" if os.name == "nt" else "build/conanrun.sh")

    report = {
        "format": "mvp-cad-converter-run-report",
        "version": 1,
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "input": str(source),
        "output": str(output),
        "recognizer": str(executable),
        "environment": str(environment),
        "strict": bool(args.strict),
        "dry_run": bool(args.dry_run),
        "generate_dir": str(args.generate_dir.resolve()) if args.generate_dir else None,
        "status": "planned" if args.dry_run else "running",
    }

    def write_report(status, **extra):
        payload = dict(report)
        payload["status"] = status
        payload.update(extra)
        if args.report:
            args.report.parent.mkdir(parents=True, exist_ok=True)
            args.report.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        return payload

    if args.dry_run:
        issues = []
        if not source.is_file():
            issues.append(f"Input not found: {source}")
        if not executable.is_file():
            issues.append(f"Recognizer binary not found: {executable}")
        if not environment.is_file():
            issues.append(f"Runtime environment not found: {environment}")
        if args.generate_dir and not shutil.which(str(Path(args.mcscene).expanduser())) and not (addon / 'generator' / 'python' / 'mcscene' / '__main__.py').is_file():
            issues.append(f"mcscene not found: {args.mcscene}")
        status = "dry-run-error" if issues else "dry-run-ok"
        write_report(status, issues=issues)
        if issues:
            for issue in issues:
                print(issue, file=sys.stderr)
            return 1
        print("DRY RUN OK")
        print(f"Input: {source}")
        print(f"Output: {output}")
        print(f"Recognizer: {executable}")
        if args.generate_dir:
            print(f"Generate dir: {args.generate_dir.resolve()}")
        return 0

    if not executable.is_file() or not environment.is_file():
        print("Recognizer is not built. See recognizer/README.md.", file=sys.stderr)
        write_report("error", error="recognizer_not_built")
        return 1
    fd, name = tempfile.mkstemp(prefix=".geant4-scene-", suffix=".json", dir=output.parent)
    os.close(fd)
    candidate = Path(name)
    workspace = None
    try:
        runtime_env = None
        if os.name == "nt":
            runtime_env = windows_runtime_environment(environment)
            command = [str(executable), "--input", str(source), "--output", str(candidate)]
        else:
            command = ["/bin/bash", "-c", '. "$1"; exec "$2" "${@:3}"',
                       "recognizer", str(environment), str(executable),
                       "--input", str(source), "--output", str(candidate)]
        if args.default_material:
            command += ["--default-material", args.default_material]
        result = subprocess.run(command, capture_output=True, text=True, env=runtime_env)
        if result.returncode == 3 and not args.no_geouned:
            # Original exchange files remain untouched; all temporary fragments
            # and the expanded graph are removed even after a failed conversion.
            workspace = tempfile.TemporaryDirectory(prefix=".geouned-", dir=output.parent)
            prefix = command[:command.index('--input')]
            backend = GeounedFallback(prefix, runtime_env, args.freecad_python, args.decomposition_timeout)
            prepared = backend.prepare(source, Path(workspace.name))
            expanded_command = list(command)
            expanded_command[expanded_command.index('--input') + 1] = str(prepared)
            result = subprocess.run(expanded_command, capture_output=True, text=True, env=runtime_env)
            if result.returncode == 3:
                print("GEOUNED разбил форму, но часть не представляется поддерживаемыми примитивами. Меши отключены.", file=sys.stderr)
        if result.returncode:
            message = result.stderr or result.stdout or f"Recognizer exited with code {result.returncode}"
            print(message, file=sys.stderr, end="\n")
            write_report("error", error="recognizer_failed", returncode=result.returncode, stderr=result.stderr, stdout=result.stdout)
            return result.returncode if result.returncode > 0 else 1
        validate_cmd = [sys.executable, str(package / "standard/validate.py"), str(candidate)]
        if args.strict:
            validate_cmd.append('--strict')
        validation = subprocess.run(validate_cmd, capture_output=True, text=True)
        if validation.returncode:
            print(validation.stdout + validation.stderr, file=sys.stderr)
            write_report("error", error="validation_failed", validation_stdout=validation.stdout, validation_stderr=validation.stderr)
            return validation.returncode
        if validation.stdout:
            print(validation.stdout, end="")
        os.replace(candidate, output)
        print(f"JSON jinr-mc-scene 0.1: {output}\nValidation: OK", flush=True)
        if args.generate_dir:
            generate_project(args.mcscene, output, args.generate_dir.resolve())
        write_report("ok", validation_stdout=validation.stdout)
        return 0
    except (OSError, subprocess.SubprocessError) as error:
        print(f"Recognizer failed: {error}", file=sys.stderr)
        try:
            write_report("error", error=str(error), error_type=type(error).__name__)
        except Exception:
            pass
        return 1
    finally:
        candidate.unlink(missing_ok=True)
        if workspace is not None:
            workspace.cleanup()


if __name__ == "__main__":
    sys.exit(main())
