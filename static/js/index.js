        $(document).ready(function() {
            let currentPlaylistId = '';
            let batchTaskId = null;
            let batchPollTimer = null;
            let playlistTracks = [];
            let playlistPage = 1;
            let playlistPageSize = 20;
            let mylistsLoading = false;

            function respMsg(data) {
                return (data && (data.message || (data.data && data.data.msg))) || '未知错误';
            }
            function forceRefreshPayload() {
                return $('#force-refresh').is(':checked') ? { refresh: 1 } : {};
            }
            // 行内反馈：type 为空 = 普通信息，'error' = 错误，'success' = 成功
            function setStatus(id, text, type) {
                const $el = $(id);
                if (!$el.length) return;
                $el.text(text || '');
                $el.removeClass('is-error is-success');
                if (type) $el.addClass('is-' + type);
            }
            // 按钮忙碌态：保存原始 HTML（含箭头图标），忙碌时显示 spinner + 文案，结束后完整还原
            function setBusy(btn, busy, busyText) {
                const $btn = $(btn);
                if (!$btn.length) return;
                if (busy) {
                    if (!$btn.data('idle-html')) $btn.data('idle-html', $btn.html());
                    const text = $('<div>').text(busyText || '处理中…').html();
                    $btn.prop('disabled', true).attr('aria-busy', 'true')
                        .html('<span class="btn-spinner" aria-hidden="true"></span><span class="btn-label">' + text + '</span>');
                } else {
                    const idle = $btn.data('idle-html');
                    $btn.prop('disabled', false).removeAttr('aria-busy');
                    if (idle) $btn.html(idle);
                }
            }
            function prefersReducedMotion() {
                return !!(window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches);
            }
            function scrollToSelector(selector) {
                const $el = $(selector);
                if (!$el.length) return;
                const top = $el.offset().top;
                if (prefersReducedMotion()) {
                    window.scrollTo(0, top);
                } else {
                    $('html,body').animate({ scrollTop: top }, 300);
                }
            }
            function updateResultVisibility(mode) {
                const map = {
                    search: '#search-result',
                    parse: '#song-info',
                    playlist: '#playlist-result',
                    album: '#album-result'
                };
                let anyVisible = false;
                ['#search-result', '#song-info', '#playlist-result', '#album-result'].forEach(function(id) {
                    // 「我的歌单」里点击歌单时，歌单结果仍显示在下方
                    const shouldShow = map[mode] === id || (mode === 'mylists' && id === '#playlist-result');
                    $(id).toggleClass('mode-hidden', !shouldShow);
                    if (shouldShow && !$(id).hasClass('d-none')) anyVisible = true;
                });
                // 没有任何结果时显示空状态引导
                $('#empty-state').toggleClass('d-none', anyVisible);
            }

            // 主题皮肤切换
            const THEMES = ['netease-dark', 'light-fresh', 'vinyl-retro', 'aurora-blue'];
            function applyTheme(theme) {
                if (THEMES.indexOf(theme) === -1) theme = 'netease-dark';
                document.documentElement.setAttribute('data-theme', theme);
                $('.skin-btn').removeClass('is-active').attr('aria-pressed', 'false')
                    .filter('[data-theme="' + theme + '"]').addClass('is-active').attr('aria-pressed', 'true');
                try { localStorage.setItem('netease_theme', theme); } catch (e) {}
                if (window.__glassHqApi) {
                    window.requestAnimationFrame(function () {
                        try { window.__glassHqApi.refreshGlass(); } catch (e) {}
                    });
                }
            }
            applyTheme(document.documentElement.getAttribute('data-theme') || 'netease-dark');
            $('#skin-bar').on('click', '.skin-btn', function() {
                applyTheme($(this).data('theme'));
            });
            // 初始化：同步功能页签的 aria-selected 与空状态显示
            $('.mode-tab').each(function() {
                $(this).attr('aria-selected', $(this).hasClass('is-active') ? 'true' : 'false');
            });
            updateResultVisibility($('#mode-select').val() || 'search');

            // 登录状态入口
            function updateLoginEntry(loggedIn, activeLabel) {
                $('#login-dot').toggleClass('is-online', !!loggedIn);
                $('#login-entry-text').text(loggedIn ? (activeLabel ? '已登录 · ' + activeLabel : '已登录') : '登录');
                $('#login-entry').attr('title', loggedIn ? '已登录，点击查看或切换账号' : '网易云账号登录');
            }
            $.getJSON('/api/login/status').done(function(res) {
                if (res && res.success) updateLoginEntry(res.data && res.data.logged_in, res.data && res.data.active_label);
            }).fail(function() {
                updateLoginEntry(false);
            });

            function renderBatchTask(t) {
                const running = (t.status === 'pending' || t.status === 'running');
                let statusText = '准备中...';
                if (t.status === 'pending' || t.phase === 'fetching') statusText = '正在获取歌单信息...';
                if (t.status === 'running') statusText = '正在下载：' + (t.playlist_name || '歌单');
                if (t.status === 'completed') statusText = '✅ 下载完成：' + (t.playlist_name || '歌单');
                if (t.status === 'cancelled') statusText = '⏹ 已取消';
                if (t.status === 'failed') statusText = '❌ 任务失败';
                $('#batch-status-text').text(statusText);

                const bar = $('#batch-progress-bar');
                bar.removeClass('bg-success bg-danger bg-secondary');
                if (t.total > 0) {
                    const pct = Math.min(100, Math.round((t.completed / t.total) * 100));
                    bar.css('width', pct + '%');
                } else {
                    bar.css('width', running ? '100%' : '0%');
                }
                if (running) {
                    bar.addClass('progress-bar-striped progress-bar-animated');
                } else {
                    bar.removeClass('progress-bar-animated');
                    if (t.status === 'completed') bar.addClass('bg-success');
                    else if (t.status === 'failed') bar.addClass('bg-danger');
                    else bar.addClass('bg-secondary');
                }

                let detail = '';
                if (t.total > 0) {
                    detail = `共 ${t.total} 首 · 已完成 ${t.completed} · 成功 ${t.success} · 失败 ${t.failed}`;
                    if (running && t.current) detail += ` · 当前：${t.current}`;
                    detail += '（文件由服务端后台下载，页面关闭不影响任务）';
                } else {
                    detail = t.message || '';
                }
                $('#batch-detail-text').text(detail);

                const errBox = $('#batch-errors').empty();
                if (t.errors && t.errors.length > 0) {
                    t.errors.slice(0, 10).forEach(function(e) {
                        errBox.append($('<div>').text(`失败：${e.name || e.id} - ${e.error || ''}`));
                    });
                    if (t.errors.length > 10) {
                        errBox.append($('<div>').text(`... 共 ${t.errors.length} 首失败`));
                    }
                }

                $('#batch-cancel-btn').toggleClass('d-none', !running);
                const btn = $('#batch-download-btn');
                btn.prop('disabled', running).text(running ? '下载中...' : '一键下载歌单');
            }

            function pollBatchTask() {
                if (!batchTaskId) return;
                $.get('/playlist/download/status', { task_id: batchTaskId }, function(res) {
                    if (res.success && res.data) {
                        renderBatchTask(res.data);
                        if (res.data.status === 'pending' || res.data.status === 'running') {
                            batchPollTimer = setTimeout(pollBatchTask, 1000);
                        }
                    }
                }, 'json').fail(function() {
                    batchPollTimer = setTimeout(pollBatchTask, 3000);
                });
            }

            function lrctrim(lyrics) {
                const lines = lyrics.split('\n');
                const data = [];

                lines.forEach((line, index) => {
                    const matches = line.match(/\[(\d{2}):(\d{2}[\.:]?\d*)]/);
                    if (matches) {
                        const minutes = parseInt(matches[1], 10);
                        const seconds = parseFloat(matches[2].replace('.', ':')) || 0;
                        const timestamp = minutes * 60000 + seconds * 1000;

                        let text = line.replace(/\[\d{2}:\d{2}[\.:]?\d*\]/g, '').trim();
                        text = text.replace(/\s\s+/g, ' '); // Replace multiple spaces with a single space

                        data.push([timestamp, index, text]);
                    }
                });

                data.sort((a, b) => a[0] - b[0]);

                return data;
            }

            function lrctran(lyric, tlyric) {
                lyric = lrctrim(lyric);
                tlyric = lrctrim(tlyric);

                let len1 = lyric.length;
                let len2 = tlyric.length;
                let result = "";

                for (let i = 0, j = 0; i < len1 && j < len2; i++) {
                    while (lyric[i][0] > tlyric[j][0] && j + 1 < len2) {
                        j++;
                    }

                    if (lyric[i][0] === tlyric[j][0]) {
                        tlyric[j][2] = tlyric[j][2].replace('/', '');
                        if (tlyric[j][2]) {
                            lyric[i][2] += ` (翻译：${tlyric[j][2]})`;
                        }
                        j++;
                    }
                }

                for (let i = 0; i < len1; i++) {
                    let t = lyric[i][0];
                    result += `[${String(Math.floor(t / 60000)).padStart(2, '0')}:${String(Math.floor((t % 60000) / 1000)).padStart(2, '0')}.${String(t % 1000).padStart(3, '0')}]${lyric[i][2]}\n`;
                }

                return result;
            }

            function extractLinks(text) {
                var regex = /https?:\/\/\S+/g;
                var matches = text.match(regex);
                if (matches) {
                    return matches[0];
                } else {
                    return '';
                }
            }
    
            function checkValidLink(link) {
                if (link.indexOf("http") === -1 || 
                    (link.indexOf("music.163.com") === -1 && link.indexOf("163cn.tv") === -1)) {
                    return false;
                }
                return true;
            }
    
            function extractAndCheckId(text) {
                var link = extractLinks(text);
                if (checkValidLink(link)) {
                    return link;
                } else {
                    var idRegex = /\b\d+\b/g;
                    var ids = text.match(idRegex);
                    if (ids && ids.length > 0) {
                        return ids[0];
                    }
                    return '';
                }
            }

            // 顶部功能标签栏切换
            $('#mode-tabs').on('click', '.mode-tab', function() {
                const mode = $(this).data('mode');
                if ($('#mode-select').val() !== mode) {
                    $('#mode-select').val(mode).trigger('change');
                }
            });

            // 切换功能区
            $('#mode-select').on('change', function() {
                const mode = $(this).val();
                $('.mode-tab').removeClass('is-active')
                    .filter('[data-mode="' + mode + '"]').addClass('is-active');
                $('.mode-tab').each(function() {
                    $(this).attr('aria-selected', $(this).hasClass('is-active') ? 'true' : 'false');
                });
                $('#search-area').hide();
                $('#parse-area').hide();
                $('#playlist-area').hide();
                $('#album-area').hide();
                $('#download-area').hide();
                $('#mylists-area').hide();
                if (mode === 'search') {
                    $('#search-area').show();
                } else if (mode === 'parse') {
                    $('#parse-area').show();
                } else if (mode === 'playlist') {
                    $('#playlist-area').show();
                } else if (mode === 'album') {
                    $('#album-area').show();
                } else if (mode === 'download') {
                    $('#download-area').show();
                } else if (mode === 'mylists') {
                    $('#mylists-area').show();
                    loadMyPlaylists(true);
                }
                // 保留各功能上次结果，只显示当前功能对应的结果区域
                updateResultVisibility(mode);
            });
            // 搜索功能
            $('#search-btn').on('click', function() {
                const keywords = $('#search_keywords').val().trim();
                const limit = $('#search_limit').val();
                if (!keywords) {
                    setStatus('#search-status', '请输入搜索关键词', 'error');
                    $('#search_keywords').trigger('focus');
                    return;
                }
                setStatus('#search-status', '正在搜索…');
                setBusy('#search-btn', true, '搜索中…');
                $.ajax({
                    url: '/Search',
                    method: 'POST',
                    data: Object.assign({ keyword: keywords, limit: limit }, forceRefreshPayload()),
                    dataType: 'json',
                    success: function(data) {
                        if (data.status === 200) {
                            $('#search-list').empty();
                            const songs = Array.isArray(data.data) ? data.data : [];
                            songs.forEach(function(song) {
                                const item = `<li class="list-group-item d-flex justify-content-between align-items-center">
                                    <div class="track-info">
                                        <img src="${song.picUrl}" alt="" style="width:40px;height:40px;object-fit:cover;border-radius:6px;">
                                        <div class="track-text">
                                            <strong class='song-title'>${song.name}</strong> - <span>${song.artists}</span> <span class="text-muted">[${song.album}]</span>
                                        </div>
                                    </div>
                                    <div class="track-actions">
                                        <button type="button" class="btn btn-sm btn-outline-primary select-song" data-id="${song.id}" data-name="${song.name}">解析</button>
                                        <button type="button" class="btn btn-sm btn-success download-song" data-id="${song.id}" data-name="${song.name}">下载</button>
                                    </div>
                                </li>`;
                                $('#search-list').append(item);
                            });
                            $('#search-result').removeClass('d-none');
                            if (songs.length) {
                                setStatus('#search-status', '找到 ' + songs.length + ' 首歌曲');
                            } else {
                                $('#search-list').html('<li class="list-group-item">没有找到相关歌曲，换个关键词试试</li>');
                                setStatus('#search-status', '没有找到相关歌曲', 'error');
                            }
                            updateResultVisibility($('#mode-select').val());
                        } else {
                            $('#search-list').html('<li class="list-group-item">搜索失败：' + escHtml(respMsg(data)) + '</li>');
                            $('#search-result').removeClass('d-none');
                            setStatus('#search-status', '搜索失败：' + respMsg(data), 'error');
                            updateResultVisibility($('#mode-select').val());
                        }
                    },
                    error: function(xhr) {
                        const msg = (xhr.responseJSON && xhr.responseJSON.message) || '';
                        const text = '搜索失败，请重试' + (msg ? '：' + msg : '');
                        $('#search-list').html('<li class="list-group-item">' + escHtml(text) + '</li>');
                        $('#search-result').removeClass('d-none');
                        setStatus('#search-status', text, 'error');
                        updateResultVisibility($('#mode-select').val());
                    },
                    complete: function() {
                        setBusy('#search-btn', false);
                    }
                });
            });

            // 搜索结果点击解析
            $(document).on('click', '.select-song', function() {
                const songId = $(this).data('id');
                $('#song_ids').val(songId);
                $('#mode-select').val('parse').trigger('change');
                scrollToSelector('#main-form');
            });

            // 单曲解析
            $('#parse-btn').on('click', function() {
                const songIds = $('#song_ids').val().trim();
                const level = $('#level').val();
                if (!songIds) {
                    setStatus('#parse-status', '请输入歌曲 ID 或链接', 'error');
                    $('#song_ids').trigger('focus');
                    return;
                }
                setStatus('#parse-status', '正在解析…');
                setBusy('#parse-btn', true, '解析中…');
                $.post('/Song_V1', Object.assign({ url: songIds, level: level, type: 'json' }, forceRefreshPayload()), null, 'json')
                    .done(function(data) {
                        if (data.status === 200) {
                            const d = data.data || {};
                            $('#song_name').text(d.name || '');
                            $('#artist_names').text(d.ar_name || '');
                            $('#song_alname').text(d.al_name || '');
                            $('#song_level').text(d.level || '');
                            $('#song_size').text(d.size || '');
                            let processedLyrics = d.lyric || '';
                            if (d.tlyric) {
                                processedLyrics = lrctran(d.lyric || '', d.tlyric);
                            }
                            $('#lyric').html((processedLyrics || '暂无歌词').replace(/\n/g, '<br>'));
                            $('#song_url').attr('href', d.url).text('下载音乐');
                            $('#song-info').removeClass('d-none');
                            setStatus('#parse-status', '');
                            updateResultVisibility($('#mode-select').val());
                            $('#show-big-pic').data('pic', d.pic);
                            new APlayer({
                                container: document.getElementById('aplayer'),
                                lrcType: 1,
                                theme: (getComputedStyle(document.documentElement).getPropertyValue('--aplayer-theme').trim() || '#ff4257'),
                                audio: [{
                                    name: d.name,
                                    artist: d.ar_name,
                                    url: d.url,
                                    cover: d.pic,
                                    lrc: processedLyrics
                                }]
                            });
                        } else {
                            setStatus('#parse-status', '解析失败：' + respMsg(data), 'error');
                        }
                    })
                    .fail(function(xhr) {
                        const msg = (xhr.responseJSON && (xhr.responseJSON.message || (xhr.responseJSON.data && xhr.responseJSON.data.msg))) || '请求失败';
                        setStatus('#parse-status', '解析失败：' + msg, 'error');
                    })
                    .always(function() {
                        setBusy('#parse-btn', false);
                    });
            });

            // 显示大图按钮事件
            $(document).on('click', '#show-big-pic', function() {
                var picUrl = $(this).data('pic');
                $('#big-pic-img').attr('src', picUrl);
                var modal = new bootstrap.Modal(document.getElementById('bigPicModal'));
                modal.show();
            });

            // ---------- 我的歌单（只读同步「我喜欢的」+ 账号歌单） ----------
            function escHtml(v) {
                return String(v == null ? '' : v).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
            }
            function renderMylistItems(items) {
                if (!items || !items.length) {
                    return '<div class="text-muted small ps-1">暂无</div>';
                }
                let html = '';
                items.forEach(function(pl) {
                    const cover = pl.coverImgUrl || '';
                    const count = pl.trackCount != null ? pl.trackCount : 0;
                    const creator = pl.creator ? (' · ' + escHtml(pl.creator)) : '';
                    html += '<div class="list-group-item mylist-item" role="button" tabindex="0" data-id="' + escHtml(pl.id) + '" data-name="' + escHtml(pl.name) + '">' +
                        '<div class="mylist-main">' +
                        (cover ? '<img class="mylist-cover" src="' + escHtml(cover) + '" alt="cover" loading="lazy">' : '') +
                        '<div class="mylist-text"><div class="mylist-name">' + escHtml(pl.name) + '</div>' +
                        '<div class="mylist-meta">' + count + ' 首' + creator + '</div></div></div>' +
                        '<span class="badge bg-secondary">查看</span></div>';
                });
                return html;
            }
            function setMylistsAvatar(url, nickname) {
                const $img = $('#mylists-avatar');
                const $fb = $('#mylists-avatar-fallback');
                const fallbackChar = String(nickname || '♪').trim().charAt(0) || '♪';
                url = String(url || '').trim();
                if (url.indexOf('//') === 0) url = 'https:' + url;
                else if (url.indexOf('http://') === 0) url = 'https://' + url.slice(7);
                if (!url) {
                    $img.off('error.mylistsAvatar').addClass('d-none').removeAttr('src');
                    $fb.text(fallbackChar).removeClass('d-none');
                    return;
                }
                $fb.addClass('d-none');
                $img.off('error.mylistsAvatar').on('error.mylistsAvatar', function() {
                    $(this).addClass('d-none');
                    $fb.text(fallbackChar).removeClass('d-none');
                }).attr('src', url).removeClass('d-none');
            }
            function renderMyPlaylists(data) {
                data = data || {};
                const infoEl = $('#mylists-account-info');
                const contentEl = $('#mylists-content');
                setMylistsAvatar(data.avatar_url || data.avatarUrl || '', data.nickname || '');
                if (!data.logged_in) {
                    infoEl.text('未登录网易云音乐账号');
                    contentEl.html('<div class="alert alert-warning mb-0" style="margin-top:8px;">请先登录网易云音乐账号，再回到「我的歌单」刷新同步。<div class="mt-2"><a href="/login" class="btn btn-sm btn-primary">去登录</a></div></div>');
                    return;
                }
                const slotText = data.slot_label ? (data.slot_label + ' · ') : '';
                const nick = data.nickname || '';
                let info = slotText + nick;
                if (data.synced_at) info += (info ? ' · ' : '') + '上次同步：' + data.synced_at;
                infoEl.text(info || '已登录');
                const groups = [
                    { title: '我喜欢的音乐', items: data.liked ? [data.liked] : [] },
                    { title: '我创建的歌单', items: data.created || [] },
                    { title: '我收藏的歌单', items: data.collected || [] }
                ];
                let html = '';
                groups.forEach(function(g) {
                    html += '<div class="mylists-group-title">' + g.title + '（' + g.items.length + '）</div>';
                    html += '<div class="list-group">' + renderMylistItems(g.items) + '</div>';
                });
                contentEl.html(html);
            }
            function loadMyPlaylists(showLoading, forceRefresh) {
                if ($('#mode-select').val() !== 'mylists') return;
                if (mylistsLoading) return;
                mylistsLoading = true;
                const $btn = $('#mylists-refresh-btn');
                $btn.prop('disabled', true).text('同步中...');
                if (showLoading !== false) {
                    $('#mylists-status').text('正在只读同步网易云音乐「我喜欢的」和歌单列表...');
                    setMylistsAvatar('', '');
                }
                const useRefresh = !!(forceRefresh || $('#force-refresh').is(':checked'));
                const url = '/api/netease/my/playlists' + (useRefresh ? '?refresh=1' : '');
                $.getJSON(url).done(function(res) {
                    if (res && res.success) {
                        const data = res.data || {};
                        if (data.logged_in) {
                            $('#mylists-status').text('同步完成（只读展示，不会修改平台上的点赞/收藏）');
                        } else {
                            $('#mylists-status').text('');
                        }
                        renderMyPlaylists(data);
                    } else {
                        $('#mylists-status').text('');
                        $('#mylists-content').html('<div class="alert alert-danger mb-0" style="margin-top:8px;">同步失败：' + escHtml(respMsg(res)) + '</div>');
                    }
                }).fail(function(xhr) {
                    const err = (xhr.responseJSON && (xhr.responseJSON.message || (xhr.responseJSON.data && xhr.responseJSON.data.msg))) || '请求失败';
                    $('#mylists-status').text('');
                    $('#mylists-content').html('<div class="alert alert-danger mb-0" style="margin-top:8px;">同步失败：' + escHtml(err) + '</div>');
                }).always(function() {
                    mylistsLoading = false;
                    $btn.prop('disabled', false).text('刷新同步');
                });
            }
            $('#mylists-refresh-btn').on('click', function() {
                loadMyPlaylists(true, true);
            });
            $(document).on('click', '.mylist-item', function() {
                const id = String($(this).data('id') || '');
                if (!id) return;
                loadPlaylistDetail(id);
                scrollToSelector('#playlist-result');
            });
            $(document).on('keydown', '.mylist-item', function(e) {
                if (e.key === 'Enter' || e.key === ' ') {
                    e.preventDefault();
                    $(this).trigger('click');
                }
            });

            // 歌单分页渲染
            function clampPlaylistPageSize(n) {
                n = parseInt(n, 10);
                if (!isFinite(n) || n < 1) return 20;
                return Math.min(2000, n);
            }
            function renderPlaylistPage() {
                const total = playlistTracks.length;
                const pager = $('#playlist-pager');
                if (!total) {
                    $('#playlist-tracks').empty();
                    pager.addClass('d-none');
                    return;
                }
                const totalPages = Math.max(1, Math.ceil(total / playlistPageSize));
                if (playlistPage < 1) playlistPage = 1;
                if (playlistPage > totalPages) playlistPage = totalPages;
                const start = (playlistPage - 1) * playlistPageSize;
                const end = Math.min(start + playlistPageSize, total);
                $('#playlist-tracks').empty();
                for (let i = start; i < end; i++) {
                    const song = playlistTracks[i];
                    const item = `<li class="list-group-item d-flex justify-content-between align-items-center">
                        <div class="track-info">
                            <img src="${escHtml(song.picUrl || '')}" alt="" style="width:36px;height:36px;object-fit:cover;border-radius:6px;">
                            <div class="track-text">
                                <strong class="playlist-title">${i + 1}. ${escHtml(song.name || '')}</strong> - <span>${escHtml(song.artists || '')}</span> <span class="text-muted">[${escHtml(song.album || '')}]</span>
                            </div>
                        </div>
                        <div class="track-actions">
                            <button type="button" class="btn btn-sm btn-outline-primary select-song" data-id="${escHtml(song.id || '')}" data-name="${escHtml(song.name || '')}">解析</button>
                            <button type="button" class="btn btn-sm btn-success download-song" data-id="${escHtml(song.id || '')}" data-name="${escHtml(song.name || '')}">下载</button>
                        </div>
                    </li>`;
                    $('#playlist-tracks').append(item);
                }
                $('#playlist-page-info').text('第 ' + (start + 1) + '–' + end + ' 首 / 共 ' + total + ' 首');
                $('#playlist-page-num').text(playlistPage + ' / ' + totalPages + ' 页');
                $('#playlist-prev-btn').prop('disabled', playlistPage <= 1);
                $('#playlist-next-btn').prop('disabled', playlistPage >= totalPages);
                pager.removeClass('d-none');
            }
            $('#playlist-prev-btn').on('click', function() {
                if (playlistPage > 1) { playlistPage -= 1; renderPlaylistPage(); }
            });
            $('#playlist-next-btn').on('click', function() {
                const totalPages = Math.max(1, Math.ceil(playlistTracks.length / playlistPageSize));
                if (playlistPage < totalPages) { playlistPage += 1; renderPlaylistPage(); }
            });
            $('#playlist-page-size').on('change', function() {
                const val = $(this).val();
                if (val === 'custom') {
                    $('#playlist-custom-size-wrap').removeClass('d-none');
                    playlistPageSize = clampPlaylistPageSize($('#playlist-custom-size').val());
                    $('#playlist-custom-size').val(playlistPageSize);
                } else {
                    $('#playlist-custom-size-wrap').addClass('d-none');
                    playlistPageSize = clampPlaylistPageSize(val);
                }
                playlistPage = 1;
                if (playlistTracks.length) renderPlaylistPage();
            });
            $('#playlist-custom-size').on('change', function() {
                const n = clampPlaylistPageSize($(this).val());
                $(this).val(n);
                if ($('#playlist-page-size').val() === 'custom') {
                    playlistPageSize = n;
                    playlistPage = 1;
                    if (playlistTracks.length) renderPlaylistPage();
                }
            });

            // 歌单解析（歌单解析页与「我的歌单」点击歌单共用）
            function loadPlaylistDetail(pid) {
                if (!pid) return;
                currentPlaylistId = pid;
                clearTimeout(batchPollTimer);
                batchTaskId = null;
                $('#batch-progress-box').addClass('d-none');
                $('#batch-download-btn').prop('disabled', false).text('一键下载歌单');
                $('#batch-download-btn').show();
                $('#batch-quality').show();
                $('#batch-errors').empty();
                setStatus('#playlist-status', '正在解析歌单…');
                setBusy('#playlist-btn', true, '解析中…');
                $.get('/Playlist', Object.assign({ id: pid }, forceRefreshPayload()), function(data) {
                    if (data.status === 200) {
                        const pl = data.data.playlist;
                        $('#playlist-cover').attr('src', pl.coverImgUrl);
                        $('#playlist-name').text(pl.name);
                        $('#playlist-creator').text('by ' + pl.creator);
                        $('#playlist-desc').text(pl.description || '');
                        $('#playlist-count').text(pl.trackCount);
                        playlistTracks = Array.isArray(pl.tracks) ? pl.tracks : [];
                        playlistPage = 1;
                        renderPlaylistPage();
                        $('#playlist-result').removeClass('d-none');
                        setStatus('#playlist-status', '');
                        updateResultVisibility($('#mode-select').val());
                    } else {
                        playlistTracks = [];
                        $('#playlist-cover').attr('src', '');
                        $('#playlist-name').text('解析失败');
                        $('#playlist-creator').text('');
                        $('#playlist-desc').text('');
                        $('#playlist-count').text('0');
                        $('#playlist-pager').addClass('d-none');
                        $('#playlist-result').removeClass('d-none');
                        updateResultVisibility($('#mode-select').val());
                        $('#playlist-tracks').html('<li class="list-group-item">歌单解析失败：' + escHtml(respMsg(data)) + '</li>');
                        setStatus('#playlist-status', '歌单解析失败：' + respMsg(data), 'error');
                    }
                }, 'json').fail(function(xhr) {
                    playlistTracks = [];
                    const err = (xhr.responseJSON && (xhr.responseJSON.message || (xhr.responseJSON.data && xhr.responseJSON.data.msg))) || '请求失败';
                    $('#playlist-cover').attr('src', '');
                    $('#playlist-name').text('解析失败');
                    $('#playlist-creator').text('');
                    $('#playlist-desc').text('');
                    $('#playlist-count').text('0');
                    $('#playlist-pager').addClass('d-none');
                    $('#playlist-result').removeClass('d-none');
                    updateResultVisibility($('#mode-select').val());
                    $('#playlist-tracks').html('<li class="list-group-item">歌单解析失败：' + escHtml(err) + '</li>');
                    setStatus('#playlist-status', '歌单解析失败：' + err, 'error');
                }).always(function() {
                    setBusy('#playlist-btn', false);
                });
            }
            $('#playlist-btn').on('click', function() {
                let pid = $('#playlist_id').val().trim();
                if (!pid) {
                    setStatus('#playlist-status', '请输入歌单 ID 或链接', 'error');
                    $('#playlist_id').trigger('focus');
                    return;
                }
                const idMatch = pid.match(/playlist\?id=(\d+)/);
                if (idMatch) pid = idMatch[1];
                loadPlaylistDetail(pid);
            });
            // 专辑解析
            $(document).on('click', '#album-btn', function() {
                let aid = $('#album_id').val().trim();
                if (!aid) {
                    setStatus('#album-status', '请输入专辑 ID 或链接', 'error');
                    $('#album_id').trigger('focus');
                    return;
                }
                // 支持直接粘贴专辑链接
                const idMatch = aid.match(/album\?id=(\d+)/);
                if (idMatch) aid = idMatch[1];
                setStatus('#album-status', '正在解析专辑…');
                setBusy('#album-btn', true, '解析中…');
                $.get('/Album', Object.assign({ id: aid }, forceRefreshPayload()), function(data) {
                    if (data.status === 200) {
                        const al = data.data.album;
                        $('#album-cover').attr('src', al.coverImgUrl);
                        $('#album-name').text(al.name);
                        $('#album-artist').text(al.artist);
                        $('#album-desc').text(al.description || '');
                        $('#album-count').text(al.songs.length);
                        $('#album-tracks').empty();
                        al.songs.forEach(function(song, idx) {
                            const item = `<li class="list-group-item d-flex justify-content-between align-items-center">
                                <div class="track-info">
                                    <img src="${song.picUrl}" alt="" style="width:36px;height:36px;object-fit:cover;border-radius:6px;">
                                    <div class="track-text">
                                        <strong class="playlist-title">${idx+1}. ${song.name}</strong> - <span>${song.artists}</span> <span class="text-muted">[${song.album}]</span>
                                    </div>
                                </div>
                                <div class="track-actions">
                                    <button type="button" class="btn btn-sm btn-outline-primary select-song" data-id="${song.id}" data-name="${song.name}">解析</button>
                                    <button type="button" class="btn btn-sm btn-success download-song" data-id="${song.id}" data-name="${song.name}">下载</button>
                                </div>
                            </li>`;
                            $('#album-tracks').append(item);
                        });
                        $('#album-result').removeClass('d-none');
                        setStatus('#album-status', '');
                        updateResultVisibility($('#mode-select').val());
                    } else {
                        $('#album-result').removeClass('d-none');
                        updateResultVisibility($('#mode-select').val());
                        $('#album-tracks').html('<li class="list-group-item">专辑解析失败：' + escHtml(respMsg(data)) + '</li>');
                        setStatus('#album-status', '专辑解析失败：' + respMsg(data), 'error');
                    }
                }, 'json').fail(function(xhr) {
                    const err = (xhr.responseJSON && (xhr.responseJSON.message || (xhr.responseJSON.data && xhr.responseJSON.data.msg))) || '请求失败';
                    setStatus('#album-status', '专辑解析失败：' + err, 'error');
                }).always(function() {
                    setBusy('#album-btn', false);
                });
            });

            // 音乐下载功能
            $('#download-btn').on('click', function() {
                const musicId = $('#download_id').val().trim();
                const quality = $('#download_quality').val();
                
                if (!musicId) {
                    setStatus('#download-status', '请输入音乐 ID 或链接', 'error');
                    $('#download_id').trigger('focus');
                    return;
                }
                
                // 提取ID（支持URL格式）
                let processedId = musicId;
                const idMatch = musicId.match(/song\?id=(\d+)/);
                if (idMatch) {
                    processedId = idMatch[1];
                }
                
                // 显示进度条
                setStatus('#download-status', '正在下载并写入元信息…');
                $('#download-progress').removeClass('d-none');
                setBusy('#download-btn', true, '下载中…');
                
                // 使用XMLHttpRequest来处理下载并获取响应头
                const xhr = new XMLHttpRequest();
                xhr.open('POST', '/Download', true);
                xhr.setRequestHeader('Content-Type', 'application/x-www-form-urlencoded');
                xhr.responseType = 'blob';
                
                xhr.onload = function() {
                    if (xhr.status === 200) {
                        // 获取自定义响应头
                        const downloadMessage = xhr.getResponseHeader('X-Download-Message');
                        const encodedFilename = xhr.getResponseHeader('X-Download-Filename');
                        const filename = encodedFilename ? decodeURIComponent(encodedFilename) : 'music.flac';
                        
                        // 创建下载链接
                        const blob = xhr.response;
                        const url = window.URL.createObjectURL(blob);
                        const a = document.createElement('a');
                        a.href = url;
                        a.download = filename || 'music.flac';
                        document.body.appendChild(a);
                        a.click();
                        document.body.removeChild(a);
                        window.URL.revokeObjectURL(url);
                        
                        // 显示完成提示（行内反馈，不弹窗打断）
                        setStatus('#download-status', '已开始下载：' + (filename || 'music.flac'), 'success');
                        console.log(`下载完成: ${filename}`);
                        if (downloadMessage) {
                            console.log(`服务器消息: ${downloadMessage}`);
                        }
                    } else {
                        // 后端出错时返回的是 JSON，被当成 blob 接收，这里读出错误信息
                        const reader = new FileReader();
                        reader.onload = function() {
                            let msg = '下载失败，请重试';
                            try {
                                const j = JSON.parse(reader.result);
                                msg = j.message || (j.data && j.data.msg) || msg;
                            } catch (e) {}
                            setStatus('#download-status', '下载失败：' + msg, 'error');
                            $('#download-progress').addClass('d-none');
                            setBusy('#download-btn', false);
                        };
                        reader.readAsText(xhr.response);
                        return;
                    }
                    
                    // 重置按钮状态
                    $('#download-progress').addClass('d-none');
                    setBusy('#download-btn', false);
                };
                
                xhr.onerror = function() {
                    setStatus('#download-status', '下载出错，请重试', 'error');
                    $('#download-progress').addClass('d-none');
                    setBusy('#download-btn', false);
                };
                
                // 发送请求
                const formData = `id=${encodeURIComponent(processedId)}&quality=${encodeURIComponent(quality)}` + ($('#force-refresh').is(':checked') ? '&refresh=1' : '');
                xhr.send(formData);
            });

            // 列表中的下载按钮点击事件
            // 下载按钮点击跳转到下载功能
            $(document).on('click', '.download-song', function() {
                const musicId = $(this).data('id');
                const songName = $(this).data('name');
                
                if (!musicId) {
                    setStatus('#download-status', '无法获取音乐 ID，请刷新后重试', 'error');
                    return;
                }
                
                // 填充下载ID并跳转到下载功能区域
                $('#download_id').val(musicId);
                $('#mode-select').val('download').trigger('change');
                setStatus('#download-status', '已填入歌曲 ID，确认音质后点击“下载音乐”');
                scrollToSelector('#main-form');
            });

            // 歌单批量下载：一键下载到服务端 downloads 目录
            $('#batch-download-btn').on('click', function() {
                if (!currentPlaylistId) {
                    setStatus('#playlist-status', '请先解析歌单', 'error');
                    return;
                }
                const quality = $('#batch-quality').val();
                const $btn = $(this);
                $btn.prop('disabled', true).text('正在创建任务...');
                $('#batch-progress-box').removeClass('d-none');
                $('#batch-progress-bar')
                    .removeClass('bg-success bg-danger bg-secondary')
                    .addClass('progress-bar-striped progress-bar-animated')
                    .css('width', '100%');
                $('#batch-status-text').text('正在创建任务...');
                $('#batch-detail-text').text('');
                $('#batch-errors').empty();
                $('#batch-cancel-btn').addClass('d-none');

                $.post('/playlist/download', { id: currentPlaylistId, quality: quality }, function(res) {
                    if (res.success && res.data) {
                        batchTaskId = res.data.task_id;
                        renderBatchTask(res.data);
                        if (res.data.status === 'pending' || res.data.status === 'running') {
                            clearTimeout(batchPollTimer);
                            batchPollTimer = setTimeout(pollBatchTask, 800);
                        }
                    } else {
                        const msg = res.message || '未知错误';
                        setStatus('#playlist-status', '创建批量下载任务失败：' + msg, 'error');
                        $btn.prop('disabled', false).text('一键下载歌单');
                        $('#batch-progress-box').addClass('d-none');
                    }
                }, 'json').fail(function() {
                    setStatus('#playlist-status', '创建批量下载任务失败，请检查服务是否正常', 'error');
                    $btn.prop('disabled', false).text('一键下载歌单');
                    $('#batch-progress-box').addClass('d-none');
                });
            });

            // 取消批量下载
            $('#batch-cancel-btn').on('click', function() {
                if (!batchTaskId) return;
                $(this).prop('disabled', true).text('正在取消...');
                $.post('/playlist/download/cancel', { task_id: batchTaskId }, function(res) {
                    if (res.success && res.data) {
                        renderBatchTask(res.data);
                    }
                    $('#batch-cancel-btn').prop('disabled', false).text('取消下载');
                }, 'json').fail(function() {
                    $('#batch-cancel-btn').prop('disabled', false).text('取消下载');
                });
            });
        });

        // 渐进增强：支持 WebGL2 的现代浏览器用 Glass-HQ 渲染真实折射液态玻璃，否则继续使用 CSS 毛玻璃
        (function () {
            if (!('OffscreenCanvas' in window)) return;
            // 减少动态或减少透明度时不启用折射玻璃，交给 CSS 实色兜底
            if (window.matchMedia && (window.matchMedia('(prefers-reduced-motion: reduce)').matches || window.matchMedia('(prefers-reduced-transparency: reduce)').matches)) return;
            var testCanvas = document.createElement('canvas');
            if (!testCanvas.getContext || !testCanvas.getContext('webgl2')) return;
            if (typeof CSS === 'undefined' || !CSS.supports || !CSS.supports('color', 'light-dark(#fff, #000)')) return;
            var targets = document.querySelectorAll('.skin-bar, .login-entry, .mode-tabs');
            if (!targets.length) return;
            import('/static/vendor/glass-hq/index.js').then(function (mod) {
                try {
                    targets.forEach(function (el) {
                        mod.glass(el, { radius: 'capsule', interactive: false });
                    });
                    window.__glassHqApi = mod;
                    document.documentElement.classList.add('glass-hq-ready');
                } catch (e) {
                    console.warn('Liquid Glass 初始化失败，继续使用 CSS 毛玻璃：', e);
                }
            }).catch(function (e) {
                console.warn('Liquid Glass 加载失败，继续使用 CSS 毛玻璃：', e);
            });
        })();
