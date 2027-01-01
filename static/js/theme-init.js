        // 尽早应用已保存的主题，避免刷新时闪白；首次访问跟随系统浅色/深色偏好
        (function () {
            var themes = ['netease-dark', 'light-fresh', 'vinyl-retro', 'aurora-blue'];
            var saved = null;
            try { saved = localStorage.getItem('netease_theme'); } catch (e) {}
            if (themes.indexOf(saved) === -1) {
                saved = 'netease-dark';
                try {
                    if (window.matchMedia && window.matchMedia('(prefers-color-scheme: light)').matches) {
                        saved = 'light-fresh';
                    }
                } catch (e) {}
            }
            document.documentElement.setAttribute('data-theme', saved);
        })();
