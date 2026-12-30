"""网易云音乐API模块

提供网易云音乐相关API接口的封装，包括：
- 音乐URL获取
- 歌曲详情获取
- 歌词获取
- 搜索功能
- 歌单和专辑详情
- 二维码登录
"""

import json
import logging
import math
import os
import re
import urllib.parse
import time
from datetime import datetime
from random import randrange
from pathlib import Path
from typing import Dict, List, Optional, Tuple, Any
from hashlib import md5
from enum import Enum

import requests
from cryptography.hazmat.primitives import padding
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

from http_session import create_session


logger = logging.getLogger('music_api')


class QualityLevel(Enum):
    """音质等级枚举"""
    STANDARD = "standard"      # 标准音质
    EXHIGH = "exhigh"          # 极高音质
    LOSSLESS = "lossless"      # 无损音质
    HIRES = "hires"            # Hi-Res音质
    SKY = "sky"                # 沉浸环绕声
    JYEFFECT = "jyeffect"      # 高清环绕声
    JYMASTER = "jymaster"      # 超清母带
    VIVID = "vivid"      # 臻音全景声
    DOLBY = "dolby"      # 杜比全景声


# 常量定义
class APIConstants:
    """API相关常量"""
    AES_KEY = b"e82ckenh8dichen8"
    USER_AGENT = 'Mozilla/5.0 (Windows NT 10.0; WOW64) AppleWebKit/537.36 (KHTML, like Gecko) Safari/537.36 Chrome/91.0.4472.164 NeteaseMusicDesktop/2.10.2.200154'
    REFERER = 'https://music.163.com/'
    
    # API URLs
    SONG_URL_V1 = "https://interface3.music.163.com/eapi/song/enhance/player/url/v1"
    SONG_DETAIL_V3 = "https://interface3.music.163.com/api/v3/song/detail"
    LYRIC_API = "https://interface3.music.163.com/api/song/lyric"
    SEARCH_API = 'https://music.163.com/api/cloudsearch/pc'
    PLAYLIST_DETAIL_API = 'https://music.163.com/api/v6/playlist/detail'
    ALBUM_DETAIL_API = 'https://music.163.com/api/v1/album/'
    QR_UNIKEY_API = 'https://interface3.music.163.com/eapi/login/qrcode/unikey'
    QR_LOGIN_API = 'https://interface3.music.163.com/eapi/login/qrcode/client/login'
    
    # 默认配置
    DEFAULT_CONFIG = {
        "os": "pc",
        "appver": "",
        "osver": "",
        "deviceId": "pyncm!"
    }
    
    DEFAULT_COOKIES = {
        "os": "pc",
        "appver": "",
        "osver": "",
        "deviceId": "pyncm!"
    }


class CryptoUtils:
    """加密工具类"""
    
    @staticmethod
    def hex_digest(data: bytes) -> str:
        """将字节数据转换为十六进制字符串"""
        return "".join([hex(d)[2:].zfill(2) for d in data])
    
    @staticmethod
    def hash_digest(text: str) -> bytes:
        """计算MD5哈希值"""
        return md5(text.encode("utf-8")).digest()
    
    @staticmethod
    def hash_hex_digest(text: str) -> str:
        """计算MD5哈希值并转换为十六进制字符串"""
        return CryptoUtils.hex_digest(CryptoUtils.hash_digest(text))
    
    @staticmethod
    def encrypt_params(url: str, payload: Dict[str, Any]) -> str:
        """加密请求参数"""
        url_path = urllib.parse.urlparse(url).path.replace("/eapi/", "/api/")
        digest = CryptoUtils.hash_hex_digest(f"nobody{url_path}use{json.dumps(payload)}md5forencrypt")
        params = f"{url_path}-36cd479b6b5-{json.dumps(payload)}-36cd479b6b5-{digest}"
        
        # AES加密
        padder = padding.PKCS7(algorithms.AES(APIConstants.AES_KEY).block_size).padder()
        padded_data = padder.update(params.encode()) + padder.finalize()
        cipher = Cipher(algorithms.AES(APIConstants.AES_KEY), modes.ECB())
        encryptor = cipher.encryptor()
        enc = encryptor.update(padded_data) + encryptor.finalize()
        
        return CryptoUtils.hex_digest(enc)


# 模块级共享 Session，复用连接池；Cookie 每次按请求显式传入，不依赖 Session 保存登录态
_API_SESSION = create_session(pool_connections=8, pool_maxsize=16)


def get_api_session() -> requests.Session:
    """返回共享 API Session；响应 Cookie 不会被保存。"""
    return _API_SESSION


class HTTPClient:
    """HTTP客户端类"""
    
    @staticmethod
    def post_request(url: str, params: str, cookies: Dict[str, str]) -> str:
        """发送POST请求并返回文本响应"""
        headers = {
            'User-Agent': APIConstants.USER_AGENT,
            'Referer': APIConstants.REFERER,
        }
        
        request_cookies = APIConstants.DEFAULT_COOKIES.copy()
        request_cookies.update(cookies)
        
        try:
            response = _API_SESSION.post(url, headers=headers, cookies=request_cookies,
                                   data={"params": params}, timeout=30)
            response.raise_for_status()
            return response.text
        except requests.RequestException as e:
            raise APIException(f"HTTP请求失败: {e}")
    
    @staticmethod
    def post_request_full(url: str, params: str, cookies: Dict[str, str]) -> requests.Response:
        """发送POST请求并返回完整响应对象"""
        headers = {
            'User-Agent': APIConstants.USER_AGENT,
            'Referer': APIConstants.REFERER,
        }
        
        request_cookies = APIConstants.DEFAULT_COOKIES.copy()
        request_cookies.update(cookies)
        
        try:
            response = _API_SESSION.post(url, headers=headers, cookies=request_cookies,
                                   data={"params": params}, timeout=30)
            response.raise_for_status()
            return response
        except requests.RequestException as e:
            raise APIException(f"HTTP请求失败: {e}")


class APIException(Exception):
    """API异常类"""
    pass


class NeteaseAPI:
    """网易云音乐API主类"""
    
    def __init__(self):
        self.http_client = HTTPClient()
        self.crypto_utils = CryptoUtils()
    
    def get_song_url(self, song_id: int, quality: str, cookies: Dict[str, str]) -> Dict[str, Any]:
        """获取歌曲播放URL
        
        Args:
            song_id: 歌曲ID
            quality: 音质等级 (standard, exhigh, lossless, hires, sky, jyeffect, jymaster, vivid, dolby)
            cookies: 用户cookies
            
        Returns:
            包含歌曲URL信息的字典
            
        Raises:
            APIException: API调用失败时抛出
        """
        try:
            config = APIConstants.DEFAULT_CONFIG.copy()
            config["requestId"] = str(randrange(20000000, 30000000))
            
            payload = {
                'ids': [song_id],
                'level': quality,
                'encodeType': 'mp4' if quality == 'dolby' else 'flac',
                'header': json.dumps(config),
            }

            if quality == 'sky':
                payload['immerseType'] = 'c51'
            
            params = self.crypto_utils.encrypt_params(APIConstants.SONG_URL_V1, payload)
            response_text = self.http_client.post_request(APIConstants.SONG_URL_V1, params, cookies)
            
            result = json.loads(response_text)
            if result.get('code') != 200:
                raise APIException(f"获取歌曲URL失败: {result.get('message', '未知错误')}")
            
            return result
        except (json.JSONDecodeError, KeyError) as e:
            raise APIException(f"解析响应数据失败: {e}")
    
    def get_song_detail(self, song_id: int) -> Dict[str, Any]:
        """获取歌曲详细信息
        
        Args:
            song_id: 歌曲ID
            
        Returns:
            包含歌曲详细信息的字典
            
        Raises:
            APIException: API调用失败时抛出
        """
        try:
            data = {'c': json.dumps([{"id": song_id, "v": 0}])}
            response = _API_SESSION.post(APIConstants.SONG_DETAIL_V3, data=data, timeout=30)
            response.raise_for_status()
            
            result = response.json()
            if result.get('code') != 200:
                raise APIException(f"获取歌曲详情失败: {result.get('message', '未知错误')}")
            
            return result
        except requests.RequestException as e:
            raise APIException(f"获取歌曲详情请求失败: {e}")
        except json.JSONDecodeError as e:
            raise APIException(f"解析歌曲详情响应失败: {e}")
    
    def get_lyric(self, song_id: int, cookies: Dict[str, str]) -> Dict[str, Any]:
        """获取歌词信息
        
        Args:
            song_id: 歌曲ID
            cookies: 用户cookies
            
        Returns:
            包含歌词信息的字典
            
        Raises:
            APIException: API调用失败时抛出
        """
        try:
            data = {
                'id': song_id, 
                'cp': 'false', 
                'tv': '0', 
                'lv': '0', 
                'rv': '0', 
                'kv': '0', 
                'yv': '0', 
                'ytv': '0', 
                'yrv': '0'
            }
            
            headers = {
                'User-Agent': APIConstants.USER_AGENT,
                'Referer': APIConstants.REFERER
            }
            
            response = _API_SESSION.post(APIConstants.LYRIC_API, data=data,
                                   headers=headers, cookies=cookies, timeout=30)
            response.raise_for_status()
            
            result = response.json()
            if result.get('code') != 200:
                raise APIException(f"获取歌词失败: {result.get('message', '未知错误')}")
            
            return result
        except requests.RequestException as e:
            raise APIException(f"获取歌词请求失败: {e}")
        except json.JSONDecodeError as e:
            raise APIException(f"解析歌词响应失败: {e}")
    
    def search_music(self, keywords: str, cookies: Dict[str, str], limit: int = 10) -> List[Dict[str, Any]]:
        """搜索音乐
        
        Args:
            keywords: 搜索关键词
            cookies: 用户cookies
            limit: 返回数量限制
            
        Returns:
            歌曲信息列表
            
        Raises:
            APIException: API调用失败时抛出
        """
        try:
            data = {'s': keywords, 'type': 1, 'limit': limit}
            headers = {
                'User-Agent': APIConstants.USER_AGENT,
                'Referer': APIConstants.REFERER
            }
            
            response = _API_SESSION.post(APIConstants.SEARCH_API, data=data,
                                   headers=headers, cookies=cookies, timeout=30)
            response.raise_for_status()
            
            result = response.json()
            if result.get('code') != 200:
                raise APIException(f"搜索失败: {result.get('message', '未知错误')}")
            
            songs = []
            for item in result.get('result', {}).get('songs', []):
                song_info = {
                    'id': item['id'],
                    'name': item['name'],
                    'artists': '/'.join(artist['name'] for artist in item['ar']),
                    'album': item['al']['name'],
                    'picUrl': item['al']['picUrl']
                }
                songs.append(song_info)
            
            return songs
        except requests.RequestException as e:
            raise APIException(f"搜索请求失败: {e}")
        except (json.JSONDecodeError, KeyError) as e:
            raise APIException(f"解析搜索响应失败: {e}")
    
    def get_playlist_detail(self, playlist_id: int, cookies: Dict[str, str]) -> Dict[str, Any]:
        """获取歌单详情
        
        Args:
            playlist_id: 歌单ID
            cookies: 用户cookies
            
        Returns:
            歌单详情信息
            
        Raises:
            APIException: API调用失败时抛出
        """
        try:
            data = {'id': playlist_id}
            headers = {
                'User-Agent': APIConstants.USER_AGENT,
                'Referer': APIConstants.REFERER
            }
            
            response = _API_SESSION.post(APIConstants.PLAYLIST_DETAIL_API, data=data,
                                   headers=headers, cookies=cookies, timeout=30)
            response.raise_for_status()
            
            result = response.json()
            if result.get('code') != 200:
                raise APIException(f"获取歌单详情失败: {result.get('message', '未知错误')}")
            
            playlist = result.get('playlist', {})
            info = {
                'id': playlist.get('id'),
                'name': playlist.get('name'),
                'coverImgUrl': playlist.get('coverImgUrl'),
                'creator': playlist.get('creator', {}).get('nickname', ''),
                'trackCount': playlist.get('trackCount'),
                'description': playlist.get('description', ''),
                'tracks': []
            }
            
            # 获取所有trackIds并分批获取详细信息
            track_ids = [str(t['id']) for t in playlist.get('trackIds', [])]
            for i in range(0, len(track_ids), 100):
                batch_ids = track_ids[i:i+100]
                song_data = {'c': json.dumps([{'id': int(sid), 'v': 0} for sid in batch_ids])}
                
                song_resp = _API_SESSION.post(APIConstants.SONG_DETAIL_V3, data=song_data,
                                        headers=headers, cookies=cookies, timeout=30)
                song_resp.raise_for_status()
                
                song_result = song_resp.json()
                for song in song_result.get('songs', []):
                    info['tracks'].append({
                        'id': song['id'],
                        'name': song['name'],
                        'artists': '/'.join(artist['name'] for artist in song['ar']),
                        'album': song['al']['name'],
                        'picUrl': song['al']['picUrl']
                    })
            
            return info
        except requests.RequestException as e:
            raise APIException(f"获取歌单详情请求失败: {e}")
        except (json.JSONDecodeError, KeyError) as e:
            raise APIException(f"解析歌单详情响应失败: {e}")
    
    def get_album_detail(self, album_id: int, cookies: Dict[str, str]) -> Dict[str, Any]:
        """获取专辑详情
        
        Args:
            album_id: 专辑ID
            cookies: 用户cookies
            
        Returns:
            专辑详情信息
            
        Raises:
            APIException: API调用失败时抛出
        """
        try:
            url = f'{APIConstants.ALBUM_DETAIL_API}{album_id}'
            headers = {
                'User-Agent': APIConstants.USER_AGENT,
                'Referer': APIConstants.REFERER
            }
            
            response = _API_SESSION.get(url, headers=headers, cookies=cookies, timeout=30)
            response.raise_for_status()
            
            result = response.json()
            if result.get('code') != 200:
                raise APIException(f"获取专辑详情失败: {result.get('message', '未知错误')}")
            
            album = result.get('album', {})
            info = {
                'id': album.get('id'),
                'name': album.get('name'),
                'coverImgUrl': self.get_pic_url(album.get('pic')),
                'artist': album.get('artist', {}).get('name', ''),
                'publishTime': album.get('publishTime'),
                'description': album.get('description', ''),
                'songs': []
            }
            
            for song in result.get('songs', []):
                info['songs'].append({
                    'id': song['id'],
                    'name': song['name'],
                    'artists': '/'.join(artist['name'] for artist in song['ar']),
                    'album': song['al']['name'],
                    'picUrl': self.get_pic_url(song['al'].get('pic'))
                })
            
            return info
        except requests.RequestException as e:
            raise APIException(f"获取专辑详情请求失败: {e}")
        except (json.JSONDecodeError, KeyError) as e:
            raise APIException(f"解析专辑详情响应失败: {e}")
    
    def netease_encrypt_id(self, id_str: str) -> str:
        """网易云加密图片ID算法
        
        Args:
            id_str: 图片ID字符串
            
        Returns:
            加密后的字符串
        """
        import base64
        import hashlib
        
        magic = list('3go8&$8*3*3h0k(2)2')
        song_id = list(id_str)
        
        for i in range(len(song_id)):
            song_id[i] = chr(ord(song_id[i]) ^ ord(magic[i % len(magic)]))
        
        m = ''.join(song_id)
        md5_bytes = hashlib.md5(m.encode('utf-8')).digest()
        result = base64.b64encode(md5_bytes).decode('utf-8')
        result = result.replace('/', '_').replace('+', '-')
        
        return result
    
    def get_pic_url(self, pic_id: Optional[int], size: int = 300) -> str:
        """获取网易云加密歌曲/专辑封面直链
        
        Args:
            pic_id: 封面ID
            size: 图片尺寸
            
        Returns:
            图片URL
        """
        if pic_id is None:
            return ''
        
        enc_id = self.netease_encrypt_id(str(pic_id))
        return f'https://p3.music.126.net/{enc_id}/{pic_id}.jpg?param={size}y{size}'


class QRLoginManager:
    """二维码登录管理器"""
    
    def __init__(self):
        self.http_client = HTTPClient()
        self.crypto_utils = CryptoUtils()
    
    def generate_qr_key(self) -> Optional[str]:
        """生成二维码的key
        
        Returns:
            成功返回unikey，失败返回None
            
        Raises:
            APIException: API调用失败时抛出
        """
        try:
            config = APIConstants.DEFAULT_CONFIG.copy()
            config["requestId"] = str(randrange(20000000, 30000000))
            
            payload = {
                'type': 1,
                'header': json.dumps(config)
            }
            
            params = self.crypto_utils.encrypt_params(APIConstants.QR_UNIKEY_API, payload)
            response = self.http_client.post_request_full(APIConstants.QR_UNIKEY_API, params, {})
            
            result = json.loads(response.text)
            if result.get('code') == 200:
                return result.get('unikey')
            else:
                raise APIException(f"生成二维码key失败: {result.get('message', '未知错误')}")
        except (json.JSONDecodeError, KeyError) as e:
            raise APIException(f"解析二维码key响应失败: {e}")
    
    def create_qr_login(self) -> Optional[str]:
        """创建登录二维码并在控制台显示
        
        Returns:
            成功返回unikey，失败返回None
        """
        try:
            import qrcode
            
            unikey = self.generate_qr_key()
            if not unikey:
                print("生成二维码key失败")
                return None
            
            # 创建二维码
            qr = qrcode.QRCode()
            qr.add_data(f'https://music.163.com/login?codekey={unikey}')
            qr.make(fit=True)
            
            # 在控制台显示二维码
            qr.print_ascii(tty=True)
            print("\n请使用网易云音乐APP扫描上方二维码登录")
            return unikey
        except ImportError:
            print("请安装qrcode库: pip install qrcode")
            return None
        except Exception as e:
            logger.exception("创建二维码失败: %s", e)
            print(f"创建二维码失败: {e}")
            return None
    
    def check_qr_login(self, unikey: str) -> Tuple[int, Dict[str, str]]:
        """检查二维码登录状态
        
        Args:
            unikey: 二维码key
            
        Returns:
            (登录状态码, cookie字典)
            
        Raises:
            APIException: API调用失败时抛出
        """
        try:
            config = APIConstants.DEFAULT_CONFIG.copy()
            config["requestId"] = str(randrange(20000000, 30000000))
            
            payload = {
                'key': unikey,
                'type': 1,
                'header': json.dumps(config)
            }
            
            params = self.crypto_utils.encrypt_params(APIConstants.QR_LOGIN_API, payload)
            response = self.http_client.post_request_full(APIConstants.QR_LOGIN_API, params, {})
            
            result = json.loads(response.text)
            cookie_dict = {}
            
            if result.get('code') == 803:
                # 登录成功，提取 MUSIC_U（优先使用 requests 解析好的 Cookie，失败再回退到原始响应头）
                music_u = response.cookies.get('MUSIC_U')
                if not music_u:
                    match = re.search(r'(?:^|[,\s])MUSIC_U=([^;,\s]+)', response.headers.get('Set-Cookie', ''))
                    if match:
                        music_u = match.group(1)
                if music_u:
                    cookie_dict['MUSIC_U'] = music_u
            
            return result.get('code', -1), cookie_dict
        except (json.JSONDecodeError, KeyError) as e:
            raise APIException(f"解析登录状态响应失败: {e}")
    
    def qr_login(self) -> Optional[str]:
        """完整的二维码登录流程
        
        Returns:
            成功返回cookie字符串，失败返回None
        """
        try:
            unikey = self.create_qr_login()
            if not unikey:
                return None
            
            while True:
                code, cookies = self.check_qr_login(unikey)
                
                if code == 803:
                    print("\n登录成功！")
                    return f"MUSIC_U={cookies['MUSIC_U']};os=pc;appver=8.9.70;"
                elif code == 801:
                    print("\r等待扫码...", end='')
                elif code == 802:
                    print("\r扫码成功，请在手机上确认登录...", end='')
                else:
                    print(f"\n登录失败，错误码：{code}")
                    return None
                
                time.sleep(2)
        except KeyboardInterrupt:
            print("\n用户取消登录")
            return None
        except Exception as e:
            logger.exception("登录过程中发生错误: %s", e)
            print(f"\n登录过程中发生错误: {e}")
            return None


class SMSLoginManager:
    """手机号短信验证码登录管理器"""

    CAPTCHA_SENT_API = 'https://interface.music.163.com/eapi/sms/captcha/sent'
    CELLPHONE_LOGIN_API = 'https://interface.music.163.com/eapi/w/login/cellphone'

    def __init__(self):
        self.http_client = HTTPClient()
        self.crypto_utils = CryptoUtils()

    @staticmethod
    def _parse_response(response: requests.Response) -> Dict[str, Any]:
        """解析 eapi 响应，兼容明文 JSON 与加密响应"""
        try:
            return response.json()
        except ValueError:
            pass
        raw = response.content
        if isinstance(raw, str):
            raw = raw.encode('utf-8')
        raw = raw.strip()
        try:
            if raw and all(chr(c) in '0123456789abcdefABCDEF' for c in raw):
                raw = bytes.fromhex(raw.decode('ascii'))
        except (ValueError, UnicodeDecodeError):
            pass
        try:
            cipher = Cipher(algorithms.AES(APIConstants.AES_KEY), modes.ECB())
            decryptor = cipher.decryptor()
            decrypted = decryptor.update(raw) + decryptor.finalize()
            try:
                padder = padding.PKCS7(algorithms.AES(APIConstants.AES_KEY).block_size).unpadder()
                decrypted = padder.update(decrypted) + padder.finalize()
            except ValueError:
                pass
            return json.loads(decrypted.decode('utf-8'))
        except Exception as e:
            logger.exception("解析登录响应失败: %s", e)
            raise APIException(f"解析登录响应失败: {e}") from e

    def _post_eapi(self, url: str, payload: Dict[str, Any]) -> Tuple[requests.Response, Dict[str, Any]]:
        config = APIConstants.DEFAULT_CONFIG.copy()
        config["requestId"] = str(randrange(20000000, 30000000))
        data = dict(payload)
        data['header'] = json.dumps(config)
        data['e_r'] = True
        params = self.crypto_utils.encrypt_params(url, data)
        response = self.http_client.post_request_full(
            url, params, {'os': 'pc', 'appver': '8.9.75'}
        )
        return response, self._parse_response(response)

    def send_captcha(self, phone: str, country_code: str = '86') -> Dict[str, Any]:
        """发送手机登录验证码"""
        try:
            response, result = self._post_eapi(self.CAPTCHA_SENT_API, {
                'cellphone': phone,
                'ctcode': country_code,
            })
            if result.get('code') != 200:
                msg = result.get('message') or result.get('msg') or f"错误码 {result.get('code')}"
                raise APIException(f"发送验证码失败：{msg}")
            return result
        except APIException:
            raise
        except Exception as e:
            logger.exception("发送验证码异常: %s", e)
            raise APIException(f"发送验证码异常: {e}") from e

    def login_with_captcha(self, phone: str, captcha: str, country_code: str = '86') -> Dict[str, Any]:
        """使用手机号和短信验证码登录，返回 Cookie 与账号信息"""
        try:
            response, result = self._post_eapi(self.CELLPHONE_LOGIN_API, {
                'phone': phone,
                'countrycode': country_code,
                'captcha': captcha,
                'rememberLogin': True,
            })
            if result.get('code') != 200:
                msg = result.get('message') or result.get('msg') or f"错误码 {result.get('code')}"
                raise APIException(f"登录失败：{msg}")

            cookie_dict: Dict[str, str] = {}
            # 部分版本会在响应体里直接返回 cookie 字符串
            body_cookie = result.get('cookie')
            if isinstance(body_cookie, str) and body_cookie:
                cookie_dict.update(parse_cookie_string(body_cookie))

            cookie_names = ('MUSIC_U', '__csrf', 'NMTID', 'MUSIC_A')
            set_cookie_header = response.headers.get('Set-Cookie', '')
            for name in cookie_names:
                if cookie_dict.get(name):
                    continue
                value = response.cookies.get(name)
                if not value:
                    match = re.search(rf'(?:^|[,\s;]){name}=([^;\s,]+)', set_cookie_header)
                    if match:
                        value = match.group(1)
                if value:
                    cookie_dict[name] = value

            if not cookie_dict.get('MUSIC_U'):
                raise APIException("登录成功但未获取到 MUSIC_U，请重试或改用扫码登录")

            profile = result.get('profile') or {}
            account = result.get('account') or {}
            return {
                'cookies': cookie_dict,
                'nickname': profile.get('nickname') or account.get('userName') or '',
                'userId': account.get('id') or profile.get('userId') or '',
            }
        except APIException:
            raise
        except Exception as e:
            logger.exception("手机登录异常: %s", e)
            raise APIException(f"手机登录异常: {e}") from e


# 向后兼容的函数接口
def url_v1(song_id: int, level: str, cookies: Dict[str, str]) -> Dict[str, Any]:
    """获取歌曲URL（向后兼容）"""
    api = NeteaseAPI()
    return api.get_song_url(song_id, level, cookies)


def name_v1(song_id: int) -> Dict[str, Any]:
    """获取歌曲详情（向后兼容）"""
    api = NeteaseAPI()
    return api.get_song_detail(song_id)


def lyric_v1(song_id: int, cookies: Dict[str, str]) -> Dict[str, Any]:
    """获取歌词（向后兼容）"""
    api = NeteaseAPI()
    return api.get_lyric(song_id, cookies)


def search_music(keywords: str, cookies: Dict[str, str], limit: int = 10) -> List[Dict[str, Any]]:
    """搜索音乐（向后兼容）"""
    api = NeteaseAPI()
    return api.search_music(keywords, cookies, limit)


def playlist_detail(playlist_id: int, cookies: Dict[str, str]) -> Dict[str, Any]:
    """获取歌单详情（向后兼容）"""
    api = NeteaseAPI()
    return api.get_playlist_detail(playlist_id, cookies)


def album_detail(album_id: int, cookies: Dict[str, str]) -> Dict[str, Any]:
    """获取专辑详情（向后兼容）"""
    api = NeteaseAPI()
    return api.get_album_detail(album_id, cookies)


def get_pic_url(pic_id: Optional[int], size: int = 300) -> str:
    """获取图片URL（向后兼容）"""
    api = NeteaseAPI()
    return api.get_pic_url(pic_id, size)


def qr_login() -> Optional[str]:
    """二维码登录（向后兼容）"""
    manager = QRLoginManager()
    return manager.qr_login()


# ============ Cookie 工具 ============

DEFAULT_COOKIE_FILE = str(Path(__file__).resolve().parent.parent / "cookie.txt")

# 账号信息接口（用于读取昵称、用户 ID 和 VIP 状态）
ACCOUNT_INFO_APIS = (
    "https://music.163.com/api/w/nuser/account/get",
    "https://music.163.com/api/nuser/account/get",
)
# VIP 信息接口（用于读取会员到期时间 expireTime）
VIP_INFO_APIS = (
    "https://music.163.com/api/music-vip-membership/client/vip/info",
    "https://music.163.com/api/music-vip-membership/front/vip/info",
)


def _to_int(value: Any) -> int:
    try:
        return int(value or 0)
    except (TypeError, ValueError):
        return 0


def _normalize_timestamp_ms(value: Any) -> int:
    """把秒/毫秒时间戳统一转换为毫秒；无效或过小返回 0。"""
    stamp = _to_int(value)
    if stamp > 10 ** 11:
        return stamp
    if stamp > 10 ** 9:
        return stamp * 1000
    return 0


def _collect_expire_timestamps(node: Any, depth: int = 0) -> List[int]:
    """从接口返回结构里收集 VIP 的 expireTime 字段（毫秒时间戳）。"""
    if depth > 5:
        return []
    timestamps: List[int] = []
    if isinstance(node, dict):
        for key, value in node.items():
            if key == "expireTime":
                ts = _normalize_timestamp_ms(value)
                if ts:
                    timestamps.append(ts)
            elif isinstance(value, (dict, list)):
                timestamps.extend(_collect_expire_timestamps(value, depth + 1))
    elif isinstance(node, list):
        for item in node:
            if isinstance(item, (dict, list)):
                timestamps.extend(_collect_expire_timestamps(item, depth + 1))
    return timestamps


def _fetch_vip_expire_timestamp(cookies: Dict[str, str], headers: Dict[str, str], fallback_data: Any = None) -> int:
    """查询 VIP 到期时间；优先使用 vip/info，失败时回退到账号信息中的到期字段。"""
    timestamps = _collect_expire_timestamps(fallback_data)
    for url in VIP_INFO_APIS:
        try:
            response = _API_SESSION.get(
                url,
                cookies=cookies,
                headers=headers,
                params={"timestamp": int(time.time() * 1000)},
                timeout=5,
            )
            response.raise_for_status()
            payload = response.json()
            if not isinstance(payload, dict):
                continue
            data = payload.get("data") if isinstance(payload.get("data"), dict) else payload
            if not isinstance(data, dict):
                continue
            timestamps.extend(_collect_expire_timestamps(data))
            if timestamps:
                break
        except Exception as e:
            logger.debug("获取 VIP 到期时间失败，尝试下一个接口: %s", e, exc_info=True)
            continue
    return max(timestamps) if timestamps else 0


def _build_vip_expire_info(expire_ts_ms: int) -> Dict[str, Any]:
    """根据到期毫秒时间戳生成前端展示用的剩余/已过期天数信息。"""
    info: Dict[str, Any] = {
        "vip_expire_ts": None,
        "vip_expire_at": None,
        "vip_expire_status": None,
        "vip_days_left": 0,
        "vip_days_expired": 0,
        "vip_expire_text": "",
    }
    if not expire_ts_ms:
        return info
    now_ms = int(time.time() * 1000)
    expire_dt = datetime.fromtimestamp(expire_ts_ms / 1000)
    date_text = expire_dt.strftime("%Y-%m-%d")
    info.update({
        "vip_expire_ts": expire_ts_ms,
        "vip_expire_at": expire_dt.strftime("%Y-%m-%d %H:%M"),
    })
    if expire_ts_ms > now_ms:
        diff_ms = expire_ts_ms - now_ms
        days_left = max(0, math.ceil(diff_ms / 86400000))
        info.update({"vip_expire_status": "active", "vip_days_left": days_left})
        if days_left <= 0 or expire_dt.date() == datetime.fromtimestamp(now_ms / 1000).date():
            info["vip_expire_text"] = f"VIP 今天到期（{expire_dt.strftime('%H:%M')}）"
        else:
            info["vip_expire_text"] = f"VIP 还有 {days_left} 天到期（{date_text}）"
    else:
        diff_ms = now_ms - expire_ts_ms
        days_expired = max(0, diff_ms // 86400000)
        info.update({"vip_expire_status": "expired", "vip_days_expired": days_expired})
        if days_expired <= 0:
            info["vip_expire_text"] = f"VIP 今天已过期（{date_text}）"
        else:
            info["vip_expire_text"] = f"VIP 已过期 {days_expired} 天（{date_text}）"
    return info


def fetch_account_info(cookies: Dict[str, str]) -> Dict[str, Any]:
    """查询 Cookie 对应网易云账号的昵称、VIP 状态及 VIP 到期/过期天数。

    返回字段:
        account_valid: True=账号有效，False=Cookie 无效/已失效，None=网络异常无法确认
        is_vip: True=VIP，False=非 VIP，None=状态未知
        vip_expire_status: active=VIP 未过期，expired=VIP 已过期，None=无到期信息
        vip_days_left / vip_days_expired: 剩余天数 / 已过期天数
        vip_expire_text: 供页面直接显示的中文文案
    """
    result: Dict[str, Any] = {
        "account_valid": None,
        "nickname": "",
        "userId": "",
        "avatarUrl": "",
        "is_vip": None,
        "vip_type": 0,
        "vip_expire_ts": None,
        "vip_expire_at": None,
        "vip_expire_status": None,
        "vip_days_left": 0,
        "vip_days_expired": 0,
        "vip_expire_text": "",
        "error": "",
    }
    if not cookies or not cookies.get("MUSIC_U"):
        result.update({"account_valid": False, "is_vip": False})
        return result

    headers = {
        "User-Agent": APIConstants.USER_AGENT,
        "Referer": APIConstants.REFERER,
    }
    last_error = ""
    had_valid_response = False
    for url in ACCOUNT_INFO_APIS:
        try:
            response = _API_SESSION.get(
                url,
                cookies=cookies,
                headers=headers,
                params={"timestamp": int(time.time() * 1000)},
                timeout=8,
            )
            response.raise_for_status()
            payload = response.json()
            data = payload.get("data") if isinstance(payload, dict) and isinstance(payload.get("data"), dict) else payload
            if not isinstance(data, dict):
                last_error = "接口返回格式异常"
                continue

            had_valid_response = True
            account = data.get("account") or {}
            profile = data.get("profile") or {}
            if not account and not profile:
                last_error = "Cookie 无效或已过期"
                continue

            vip_type = max(_to_int(account.get("vipType")), _to_int(profile.get("vipType")))
            rights = profile.get("vipRights") or {}
            rights_level = 0
            if isinstance(rights, dict):
                music_package = rights.get("musicPackage") or {}
                rights_level = max(
                    _to_int(rights.get("redVipLevel")),
                    _to_int(rights.get("blackVipLevel")),
                    _to_int(music_package.get("vipLevel")) if isinstance(music_package, dict) else 0,
                )
            extra_level = max(
                rights_level,
                _to_int(profile.get("redVipLevel")),
                _to_int(profile.get("blackVipLevel")),
            )
            is_vip = vip_type > 0 or extra_level > 0
            expire_ts = _fetch_vip_expire_timestamp(cookies, headers, data)
            if expire_ts:
                is_vip = expire_ts > int(time.time() * 1000)
            expire_info = _build_vip_expire_info(expire_ts)

            result.update({
                "account_valid": True,
                "nickname": str(profile.get("nickname") or account.get("userName") or ""),
                "userId": str(account.get("id") or profile.get("userId") or ""),
                "avatarUrl": str(profile.get("avatarUrl") or ""),
                "is_vip": is_vip,
                "vip_type": vip_type,
                "error": "",
            })
            result.update(expire_info)
            return result
        except Exception as e:
            last_error = str(e)
            logger.warning("获取网易云账号信息失败: %s", e, exc_info=True)
            continue

    if had_valid_response:
        result.update({"account_valid": False, "is_vip": False, "error": last_error or "Cookie 无效或已过期"})
    else:
        result.update({"error": last_error or "获取账号信息失败"})
    return result


def load_cookies(path: str = DEFAULT_COOKIE_FILE) -> Dict[str, str]:
    """从 cookie.txt 直接读取并解析为 dict

    支持标准 ``NMTID=xxx; _ntes_nnid=xxx; ...`` 格式。
    文件不存在或解析失败返回空 dict（不抛异常，调用方决定如何处理）。
    """
    if not os.path.isfile(path):
        return {}
    try:
        with open(path, "r", encoding="utf-8") as f:
            content = f.read().strip()
    except OSError:
        return {}
    return parse_cookie_string(content)


def parse_cookie_string(cookie_string: str) -> Dict[str, str]:
    """把 ``k1=v1; k2=v2`` 格式字符串解析为 dict

    支持 ``;`` 或 ``\\n`` 作为分隔符。
    """
    cookies: Dict[str, str] = {}
    if not cookie_string:
        return cookies
    cookie_string = cookie_string.strip()
    if not cookie_string:
        return cookies
    for sep in (";", "\n"):
        if sep in cookie_string:
            pairs = cookie_string.split(sep)
            break
    else:
        pairs = [cookie_string]
    for pair in pairs:
        pair = pair.strip()
        if not pair or "=" not in pair:
            continue
        key, value = pair.split("=", 1)
        key = key.strip()
        value = value.strip()
        if key and value:
            cookies[key] = value
    return cookies


if __name__ == "__main__":
    # 测试代码
    print("网易云音乐API模块")
    print("支持的功能:")
    print("- 歌曲URL获取")
    print("- 歌曲详情获取")
    print("- 歌词获取")
    print("- 音乐搜索")
    print("- 歌单详情")
    print("- 专辑详情")
    print("- 二维码登录")
