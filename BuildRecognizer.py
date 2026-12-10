# -*- coding: utf-8 -*-
"""Asynchronous recognizer build through QProcess, for desktop Windows/Linux.

No sudo/pip/system-package installation. Conan/CMake are selected executables;
compiler/toolchain must exist. The default Conan profile is detected only when
missing; existing profiles are never overwritten. Output stays in recognizer/build.
"""
import codecs
import os
from pathlib import Path
import re
import shutil
import signal
import sys

import FreeCAD as App
import FreeCADGui as Gui
try:
    from PySide import QtCore, QtWidgets
except ImportError:
    from PySide import QtCore, QtGui as QtWidgets

ADDON_DIR = Path(__file__).resolve().parent
_dialog = None


def build_environment():
    env = QtCore.QProcessEnvironment.systemEnvironment()
    for name in ("PYTHONHOME", "PYTHONPATH", "LD_LIBRARY_PATH", "LD_PRELOAD",
                 "QT_PLUGIN_PATH", "QT_QPA_PLATFORM_PLUGIN_PATH"):
        env.remove(name)
    # AppImage inserts its bundled programs before system tools in PATH.
    appdir = env.value("APPDIR")
    if appdir:
        prefix = os.path.normcase(os.path.abspath(appdir)) + os.sep
        entries = [p for p in env.value("PATH").split(os.pathsep)
                   if p and not (os.path.normcase(os.path.abspath(p)) + os.sep).startswith(prefix)]
        env.insert("PATH", os.pathsep.join(entries))
    env.insert("PYTHONUNBUFFERED", "1")
    env.insert("PYTHONIOENCODING", "utf-8")
    env.insert("CLICOLOR", "0")
    env.insert("NO_COLOR", "1")
    return env


def find_tool(value, env):
    value = str(value).strip().strip('"')
    if not value:
        return None
    if Path(value).is_file():
        path = str(Path(value).resolve())
    else:
        path = shutil.which(value, path=env.value("PATH"))
    if not path or (os.name != "nt" and not os.access(path, os.X_OK)):
        return None
    # QProcess starts native executables directly, without an implicit shell.
    if os.name == "nt" and Path(path).suffix.lower() not in (".exe", ".com"):
        return None
    return path


def is_building():
    return _dialog is not None and _dialog.busy


class BuildDialog(QtWidgets.QDialog):
    def __init__(self):
        super().__init__(Gui.getMainWindow())
        self.setWindowTitle("Собрать распознаватель")
        self.resize(900, 620)
        self.busy = False
        self.cancelled = False
        self.project = ADDON_DIR / "recognizer"
        self.build_dir = self.project / "build"
        self._log = None
        self._stage_live = False
        self._stage_text = ""
        self._group_pid = None
        self._settings = App.ParamGet("User parameter:BaseApp/Preferences/Mod/CADGeometryConverter")
        self.env = build_environment()
        layout = QtWidgets.QVBoxLayout(self)
        note = QtWidgets.QLabel(
            "Сборка C++-распознавателя на этом компьютере. Нужны Conan 2, CMake ≥ 3.23 и компилятор C++17.\n"
            "Linux: GCC/Clang и Make или Ninja. Windows: Visual Studio Build Tools с C++/Windows SDK "
            "либо настроенный профиль другого компилятора. Первый запуск может скачивать и собирать зависимости.")
        note.setWordWrap(True)
        layout.addWidget(note)
        form = QtWidgets.QFormLayout()
        self.conan = QtWidgets.QLineEdit(self._settings.GetString("ConanExecutable", find_tool("conan", self.env) or "conan"))
        self.cmake = QtWidgets.QLineEdit(self._settings.GetString("CMakeExecutable", find_tool("cmake", self.env) or "cmake"))
        for label, edit in (("Conan:", self.conan), ("CMake:", self.cmake)):
            row = QtWidgets.QHBoxLayout()
            row.addWidget(edit, 1)
            browse = QtWidgets.QPushButton("Обзор…")
            browse.clicked.connect(lambda checked=False, e=edit: self._browse(e))
            row.addWidget(browse)
            form.addRow(label, row)
        self.profile = QtWidgets.QLineEdit(self._settings.GetString("ConanProfile", "default"))
        form.addRow("Профиль Conan:", self.profile)
        self.jobs = QtWidgets.QSpinBox()
        self.jobs.setRange(1, max(1, os.cpu_count() or 1))
        self.jobs.setValue(min(4, os.cpu_count() or 1))
        form.addRow("Потоков сборки:", self.jobs)
        layout.addLayout(form)
        self.status = QtWidgets.QLabel("Готов к сборке. Закройте программы, использующие собираемый recognizer.")
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        self.output = QtWidgets.QPlainTextEdit()
        self.output.setReadOnly(True)
        self.output.document().setMaximumBlockCount(10000)
        layout.addWidget(self.output, 1)
        row = QtWidgets.QHBoxLayout()
        self.start_button = QtWidgets.QPushButton("Собрать")
        self.start_button.clicked.connect(self.start_build)
        self.stop_button = QtWidgets.QPushButton("Остановить")
        self.stop_button.setEnabled(False)
        self.stop_button.clicked.connect(self.cancel_build)
        self.close_button = QtWidgets.QPushButton("Закрыть")
        self.close_button.clicked.connect(self.close)
        row.addWidget(self.start_button)
        row.addWidget(self.stop_button)
        row.addStretch(1)
        row.addWidget(self.close_button)
        layout.addLayout(row)
        self.process = QtCore.QProcess(self)
        self.process.setProcessChannelMode(QtCore.QProcess.MergedChannels)
        self.process.readyReadStandardOutput.connect(self._read_output)
        self.process.finished.connect(self._finished_stage)
        self.process.errorOccurred.connect(self._process_error)
        self._decoder = codecs.getincrementaldecoder("utf-8")("replace")

    def _browse(self, edit):
        path, _ = QtWidgets.QFileDialog.getOpenFileName(self, "Выберите исполняемый файл", edit.text())
        if path:
            edit.setText(path)

    def _append(self, text):
        if not text:
            return
        self.output.moveCursor(self.output.textCursor().MoveOperation.End
                               if hasattr(self.output.textCursor(), "MoveOperation")
                               else self.output.textCursor().End)
        self.output.insertPlainText(text)
        self.output.ensureCursorVisible()
        if self._log:
            self._log.write(text)
            self._log.flush()

    def _set_busy(self, busy):
        self.busy = busy
        for widget in (self.conan, self.cmake, self.profile, self.jobs, self.start_button):
            widget.setEnabled(not busy)
        self.stop_button.setEnabled(busy)
        self.close_button.setEnabled(not busy)

    def start_build(self):
        if self.busy:
            return
        from Converter import is_recognizer_running
        if is_recognizer_running():
            self.status.setText("Дождись завершения распознавания перед сборкой.")
            return
        self.env = build_environment()
        self.conan_path = find_tool(self.conan.text(), self.env)
        self.cmake_path = find_tool(self.cmake.text(), self.env)
        if not self.conan_path or not self.cmake_path:
            self.status.setText("Не найдены Conan/CMake. Установите их и укажите пути к исполняемым файлам. "
                                "Компилятор устанавливается отдельно.")
            return
        if not (self.project / "CMakeLists.txt").is_file() or not (self.project / "conanfile.txt").is_file():
            self.status.setText("Не найдены исходники recognizer рядом с аддоном.")
            return
        profile = str(self.profile.text()).strip()
        if not profile:
            self.status.setText("Укажите профиль Conan, например default.")
            return
        self.profile_name = profile
        try:
            self.build_dir.mkdir(parents=True, exist_ok=True)
            self._log = (self.build_dir / "build.log").open("w", encoding="utf-8")
        except OSError as exc:
            self.status.setText("Не удалось создать каталог/лог сборки: " + str(exc))
            return
        self.output.clear()
        self.cancelled = False
        self._set_busy(True)
        self._settings.SetString("ConanExecutable", self.conan_path)
        self._settings.SetString("CMakeExecutable", self.cmake_path)
        self._settings.SetString("ConanProfile", profile)
        self._append("Папка проекта: %s\nЛог: %s\n" % (self.project, self.build_dir / "build.log"))
        self._launch("conan_version", "Проверка Conan", self.conan_path, ["--version"])

    def _launch(self, stage, label, program, arguments):
        if self.cancelled:
            self._complete(False, "Сборка остановлена.")
            return
        self.stage = stage
        self._stage_text = ""
        self._decoder = codecs.getincrementaldecoder("utf-8")("replace")
        self._stage_live = True
        self._group_pid = None
        self.status.setText(label)
        self._append("\n=== %s ===\n%s\n" % (label, " ".join([program] + arguments)))
        self.process.setWorkingDirectory(str(self.project))
        self.process.setProcessEnvironment(self.env)
        # On Linux, a separate process group lets Stop also stop compilers and
        # package builds started by CMake/Conan. No shell interprets arguments.
        setsid = find_tool("setsid", self.env) if sys.platform.startswith("linux") else None
        self._uses_group = bool(setsid)
        if setsid:
            arguments = [program] + arguments
            program = setsid
        self.process.start(program, arguments)

    def _read_output(self):
        text = self._decoder.decode(bytes(self.process.readAllStandardOutput()))
        self._stage_text = (self._stage_text + text)[-65536:]
        self._append(text)

    def _process_error(self, error):
        if error == QtCore.QProcess.FailedToStart and self._stage_live:
            self._stage_live = False
            self._complete(False, "Не удалось запустить инструмент: " + self.process.errorString())

    def _finished_stage(self, code, status):
        if not self._stage_live:
            return
        self._read_output()
        tail = self._decoder.decode(b"", final=True)
        self._stage_text += tail
        self._append(tail)
        self._stage_live = False
        if self.cancelled:
            self._complete(False, "Сборка остановлена.")
            return
        if status != QtCore.QProcess.NormalExit:
            self._complete(False, "Инструмент аварийно завершился. Подробности — в логе.")
            return
        if code != 0:
            if self.stage == "profile" and self.profile_name == "default":
                self._launch("detect", "Создание отсутствующего профиля Conan", self.conan_path,
                             ["profile", "detect"])
                return
            self._complete(False, "Ошибка этапа «%s», код %d. Подробности — в логе." % (self.stage, code))
            return
        if self.stage == "conan_version":
            match = re.search(r"Conan version\s+(\d+)\.", self._stage_text, re.I)
            if not match or int(match.group(1)) != 2:
                self._complete(False, "Нужен Conan версии 2.x.")
                return
            self._launch("cmake_version", "Проверка CMake", self.cmake_path, ["--version"])
        elif self.stage == "cmake_version":
            match = re.search(r"cmake version\s+(\d+)\.(\d+)", self._stage_text, re.I)
            if not match or tuple(map(int, match.groups())) < (3, 23):
                self._complete(False, "Нужен CMake версии 3.23 или новее.")
                return
            self._launch("profile", "Проверка профиля Conan", self.conan_path,
                         ["profile", "path", self.profile_name])
        elif self.stage in ("profile", "detect"):
            self._launch("dependencies", "Загрузка/сборка зависимостей", self.conan_path,
                         ["install", str(self.project), "--output-folder=" + str(self.build_dir),
                          "-pr:h", self.profile_name, "-pr:b", self.profile_name,
                          "-s:h", "build_type=Release", "-s:h", "compiler.cppstd=17", "--build=missing"])
        elif self.stage == "dependencies":
            toolchain = self.build_dir / "conan_toolchain.cmake"
            if not toolchain.is_file():
                self._complete(False, "Conan не создал conan_toolchain.cmake. Проверьте лог и профиль.")
                return
            self._launch("configure", "Настройка CMake", self.cmake_path,
                         ["-S", str(self.project), "-B", str(self.build_dir),
                          "-DCMAKE_TOOLCHAIN_FILE=" + str(toolchain), "-DCMAKE_BUILD_TYPE=Release"])
        elif self.stage == "configure":
            self._launch("compile", "Компиляция распознавателя", self.cmake_path,
                         ["--build", str(self.build_dir), "--config", "Release", "--parallel", str(self.jobs.value())])
        elif self.stage == "compile":
            name = "recognizer.exe" if os.name == "nt" else "recognizer"
            candidates = [self.build_dir / name, self.build_dir / "Release" / name]
            binary = next((p for p in candidates if p.is_file()), None)
            if binary is None:
                self._complete(False, "Сборка завершилась без исполняемого файла recognizer. Проверьте каталог build.")
                return
            self._complete(True, "Сборка завершена: " + str(binary))

    def _complete(self, success, message):
        self._append("\n" + message + "\n")
        self.status.setText(message)
        self._set_busy(False)
        if self._log:
            self._log.close()
            self._log = None
        (App.Console.PrintMessage if success else App.Console.PrintError)(message + "\n")

    def cancel_build(self):
        if not self.busy or self.cancelled:
            return
        self.cancelled = True
        self.stop_button.setEnabled(False)
        self.status.setText("Останавливаем сборку…")
        pid = int(self.process.processId())
        if os.name == "nt" and pid:
            QtCore.QProcess.startDetached("taskkill", ["/PID", str(pid), "/T", "/F"])
        elif self._uses_group and pid:
            self._group_pid = pid
            try:
                os.killpg(pid, signal.SIGTERM)
            except ProcessLookupError:
                pass
            QtCore.QTimer.singleShot(1500, lambda p=pid: self._kill_group(p))
        else:
            self.process.terminate()
            QtCore.QTimer.singleShot(1500, self._kill_current)

    def _kill_group(self, pid):
        try:
            os.killpg(pid, signal.SIGKILL)
        except ProcessLookupError:
            pass

    def _kill_current(self):
        if self.cancelled and self.process.state() != QtCore.QProcess.NotRunning:
            self.process.kill()

    def closeEvent(self, event):
        global _dialog
        if self.busy:
            self.cancel_build()
            event.ignore()
            return
        if _dialog is self:
            _dialog = None
        super().closeEvent(event)
        self.deleteLater()


def show_build_dialog():
    global _dialog
    if _dialog is None:
        _dialog = BuildDialog()
    _dialog.show()
    _dialog.raise_()
    _dialog.activateWindow()
