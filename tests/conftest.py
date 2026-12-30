"""pytest 公共配置：让测试可以直接导入 backend 下的模块。"""

import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / 'backend'
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

# 避免测试导入 cache_store 时写入项目真实 cache 目录或尝试连接 MySQL
os.environ.setdefault('MUSIC_CACHE_DIR', tempfile.mkdtemp(prefix='netease-cache-tests-'))
os.environ.setdefault('CACHE_BACKEND', 'sqlite')
os.environ.setdefault('CACHE_CLEANUP_INTERVAL_SEC', '0')
