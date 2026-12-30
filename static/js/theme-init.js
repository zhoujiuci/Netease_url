        // 尽早应用已保存的主题，避免刷新时闪白
        (function () {
            var themes = ['netease-dark', 'light-fresh', 'vinyl-retro', 'aurora-blue'];
            var saved = 'netease-dark';
            try { saved = localStorage.getItem('netease_theme') || 'netease-dark'; } catch (e) {}
            if (themes.indexOf(saved) === -1) saved = 'netease-dark';
            document.documentElement.setAttribute('data-theme', saved);
        })();
