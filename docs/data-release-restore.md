# AI Rates 資料 Release 還原指南

公司電腦上的 Agent 可依本文件把同一個 GitHub Release 的所有資料分卷還原到 AI Rates 專案。專案根目錄是包含 `manage.py` 和 `run.ps1` 的目錄。請用實際路徑，並先確認使用者要更新的是哪一份工作台。資料庫還原到專案根目錄的 `data/`，獨立業務文件依原路徑補到 `.runtime/workspace/data/`。

## 下載與準備

1. 用已有該 repository 讀取權限的 GitHub 帳號，開啟使用者指定的 `ai-rates-data-*` Release。下載 `manifest.json` 和清單 `parts` 中的所有檔案至同一個目錄。若有 GitHub CLI，可從下載目錄執行下列指令，並將 `<TAG>` 替換為這次 Release 的確切標籤。

   ```powershell
   gh release download <TAG> --repo AkiLin7110/AI_Rate --pattern 'manifest.json' --pattern 'ai-rates-data-*.zip*'
   ```

2. 確認工作台及排程匯入都已停止。Windows 可用專案內的 `stop_dashboard.ps1` 停止背景工作台，macOS 使用 `./stop_dashboard.sh`。若服務仍在執行，先處理停止失敗的原因。
3. 除了已下載的分卷外，專案所在磁碟還須有足夠的可用空間供程式重組 ZIP 和解壓。程式會用 `manifest.json` 的大小欄位在執行前檢查。

## 驗證、重組與安裝

將下列程式碼原樣存成下載目錄內的 `restore_data.py`。只需要 Python 3.10 以上的標準函式庫。在 PowerShell 中，以實際的下載目錄與專案根目錄執行。macOS 可將 `py -3` 換成 `python3`，並改用對應的路徑。

```powershell
py -3 'C:\下載目錄\restore_data.py' 'C:\下載目錄' 'C:\AI_Rates' --activate
```

省略 `--activate` 時會完成完整的重組、解壓和資料庫驗證，然後清除這次的暫存檔。加上 `--activate` 才會安裝資料。原有的 `data/` 與被覆蓋的獨立文件會備份到專案內 `.runtime/data-before-*`。公司電腦可以繼續使用自己的瀏覽器登入環境。請保留程式列出的備份位置，直到工作台驗收完成。

```python
import argparse
import hashlib
import json
import re
import shutil
import sqlite3
import tempfile
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from zipfile import ZipFile


def join_parts(downloads, manifest, destination):
    archive = manifest['archive']
    parts = manifest['parts']
    expected_names = [archive['name']] if len(parts) == 1 else [
        f"{archive['name']}.part{index:03d}" for index in range(1, len(parts) + 1)
    ]
    if not parts or [part['name'] for part in parts] != expected_names:
        raise ValueError('分卷順序或名稱與清單不符')

    whole = hashlib.sha256()
    total = 0
    with destination.open('xb') as combined:
        for part in parts:
            source = downloads / part['name']
            if source.stat().st_size != part['bytes']:
                raise ValueError(f'分卷大小不符：{source.name}')
            digest = hashlib.sha256()
            with source.open('rb') as stream:
                for chunk in iter(lambda: stream.read(8 * 1024 * 1024), b''):
                    digest.update(chunk)
                    whole.update(chunk)
                    combined.write(chunk)
                    total += len(chunk)
            if digest.hexdigest() != part['sha256']:
                raise ValueError(f'分卷 SHA-256 不符：{source.name}')
    if total != archive['bytes'] or whole.hexdigest() != archive['sha256']:
        raise ValueError('重組後的 ZIP 大小或 SHA-256 不符')


def extract_and_verify(archive, staging, manifest):
    with ZipFile(archive) as bundle:
        seen = set()
        files = set()
        for entry in bundle.infolist():
            name = entry.filename.rstrip('/')
            parts = PurePosixPath(name).parts
            if (
                not parts or parts[0] not in {'data', 'workspace-data'} or '/'.join(parts) != name
                or '..' in parts or '\\' in name or ':' in name or name.casefold() in seen
                or (len(parts) == 1 and not entry.is_dir())
            ):
                raise ValueError(f'ZIP 包含非預期路徑：{entry.filename}')
            seen.add(name.casefold())
            if not entry.is_dir():
                files.add(name)
        if files != set(manifest['files']) or not files:
            raise ValueError('ZIP 內的檔案與清單不符')
        if sum(entry.file_size for entry in bundle.infolist()) != manifest['uncompressed_bytes']:
            raise ValueError('ZIP 解壓大小與清單不符')
        bundle.extractall(staging)

    for name in sorted(files):
        path = staging / name
        if path.suffix == '.sqlite3':
            with closing(sqlite3.connect(path.as_uri() + '?mode=ro&immutable=1', uri=True)) as database:
                if database.execute('PRAGMA quick_check').fetchall() != [('ok',)]:
                    raise ValueError(f'SQLite 驗證失敗：{name}')
    return len(files)


def install(staging, project):
    destination = project / 'data'
    runtime = project / '.runtime'
    workspace_data = runtime / 'workspace/data'
    stamp = datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S-%fZ')
    backup = runtime / f'data-before-{stamp}'
    backup.mkdir()
    supplement = staging / 'workspace-data'
    additions = sorted(path.relative_to(supplement) for path in supplement.rglob('*') if path.is_file())
    (backup / 'workspace-files.json').write_text(
        json.dumps([path.as_posix() for path in additions], ensure_ascii=False, indent=2), encoding='utf-8'
    )

    for name in additions:
        target = workspace_data / name
        if target != target.resolve() or (target.exists() and not target.is_file()):
            raise ValueError(f'補充文件的目的地有連結或目錄衝突：{target}')

    installed = []
    if destination.exists():
        destination.rename(backup / 'data')
    try:
        (staging / 'data').rename(destination)
        for name in additions:
            target = workspace_data / name
            target.parent.mkdir(parents=True, exist_ok=True)
            previous = backup / 'workspace-data' / name
            if target.exists():
                previous.parent.mkdir(parents=True, exist_ok=True)
                target.rename(previous)
            installed.append(name)
            (supplement / name).rename(target)
    except BaseException:
        for name in reversed(installed):
            target = workspace_data / name
            target.unlink(missing_ok=True)
            previous = backup / 'workspace-data' / name
            if previous.exists():
                previous.rename(target)
        if destination.exists():
            destination.rename(staging / 'data')
        if (backup / 'data').exists():
            (backup / 'data').rename(destination)
        raise
    print(f'已還原資料庫至 {destination}')
    print(f'已安裝 {len(additions)} 份獨立文件至 {workspace_data}')
    print(f'原始資料備份在 {backup}')


def restore(downloads, project, activate):
    if not (project / 'manage.py').is_file():
        raise ValueError('專案根目錄找不到 manage.py')
    manifest = json.loads((downloads / 'manifest.json').read_text(encoding='utf-8'))
    release = manifest['release']
    archive = manifest['archive']
    if (
        manifest['version'] != 1 or not re.fullmatch(r'ai-rates-data-\d{8}-\d{6}', release)
        or archive['name'] != f'{release}.zip'
    ):
        raise ValueError('不支援的資料 Release 清單')
    if shutil.disk_usage(project).free < archive['bytes'] + manifest['uncompressed_bytes']:
        raise OSError('磁碟空間不足，無法重組與解壓資料')

    runtime = project / '.runtime'
    runtime.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='data-restore-', dir=runtime) as work:
        staging = Path(work)
        combined = staging / archive['name']
        join_parts(downloads, manifest, combined)
        count = extract_and_verify(combined, staging, manifest)
        print(f'{release} 已通過 SHA-256 與 SQLite 驗證，共 {count} 個檔案。')
        if activate:
            install(staging, project)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('downloads', type=Path)
    parser.add_argument('project', type=Path)
    parser.add_argument('--activate', action='store_true')
    args = parser.parse_args()
    restore(args.downloads.resolve(), args.project.resolve(), args.activate)
```

## 驗收與復原

用專案既有的啟動方式開啟工作台。Windows 可執行 `relaunch_dashboard.ps1`，macOS 可執行 `./relaunch_dashboard.sh`。打開一個市場資料頁及一份券商研報，確認資料和文件都能載入。程式啟動時會從 `data/document_library.sqlite3` 還原 `.runtime/workspace/` 所需文件。

若安裝後要回到原資料，先再次停止工作台及排程。把專案目前的 `data/` 改名保留，再把備份目錄下的 `data/` 移回專案根目錄。接著依備份的 `workspace-files.json`，只移開本次加入 `.runtime/workspace/data/` 的檔案，將備份目錄的 `workspace-data/` 內對應檔案移回原相對路徑，再重新啟動工作台。若工作台已啟動並寫入新資料，操作前另存這些變更。
