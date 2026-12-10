"""Host-side launcher for the optional FreeCAD/GEOUNED recognition fallback."""
import importlib.util
import os
from pathlib import Path
import shutil
import subprocess
import sys


class FreeCadRuntime:
    @staticmethod
    def command(configured, worker):
        configured = (configured or os.environ.get('CADCONVERTER_FREECAD_PYTHON')
                      or os.environ.get('APPIMAGE'))
        if configured:
            program = shutil.which(str(Path(configured).expanduser()))
            if not program:
                raise OSError('Не найден Python FreeCAD/AppImage: ' + configured)
            # Official Linux AppImages expose a `python script.py` entry point.
            if program.lower().endswith('.appimage'):
                return [program, 'python', str(worker)]
            if 'freecad' in Path(program).stem.lower() and 'python' not in Path(program).stem.lower():
                raise OSError('Укажи Python с модулем FreeCAD или FreeCAD.AppImage, а не GUI/FreeCADCmd.')
            return [program, str(worker)]
        if importlib.util.find_spec('FreeCAD') is not None:
            return [sys.executable, str(worker)]
        raise OSError('Для разложения BREP через GEOUNED нужен Python FreeCAD. '
                      'Укажи --freecad-python /путь/FreeCAD.AppImage '
                      'или настрой «Python FreeCAD / AppImage» в окне «Сцена и источник».')


class GeounedFallback:
    def __init__(self, native_prefix, native_env, runtime, timeout):
        self.native_prefix = native_prefix
        self.native_env = native_env
        self.runtime = runtime
        self.timeout = timeout

    def prepare(self, source, workspace):
        plan = workspace / 'plan.json'
        probe = subprocess.run(self.native_prefix + ['--input', str(source), '--decomposition-plan', str(plan)],
                               capture_output=True, text=True, env=self.native_env)
        if probe.returncode:
            raise OSError('Не удалось проверить BREP для GEOUNED: ' + (probe.stderr or probe.stdout))
        prepared = workspace / 'scene.json'
        worker = Path(__file__).resolve().with_name('geouned_worker.py')
        command = FreeCadRuntime.command(self.runtime, worker)
        command += ['--input', str(source), '--plan', str(plan), '--output', str(prepared)]
        print('Распознавание примитива не удалось. Разложение BREP через GEOUNED…', flush=True)
        try:
            result = subprocess.run(command, capture_output=True, text=True, timeout=self.timeout)
        except subprocess.TimeoutExpired as error:
            raise OSError('GEOUNED: превышено время разложения (' + str(self.timeout) + ' с).') from error
        if result.stdout:
            print(result.stdout, end='', flush=True)
        if result.returncode or not prepared.is_file():
            raise OSError(result.stderr or 'GEOUNED не создал подготовленную геометрию.')
        if result.stderr:
            print(result.stderr, file=sys.stderr, end='')
        return prepared
