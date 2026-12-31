# -*- coding: utf-8 -*-
"""
Turns on subtitles by itself during playback: the ones inside the video when it has the chosen language, otherwise downloaded ones.
"""
import os
import re
import time
from zlib import crc32
from modules import kodi_utils, settings

release_types = (('bluray', r'blu ?ray|bd ?rip|br ?rip|bd ?remux|bdmv|uhd|remux'), ('web', r'web|web ?dl|web ?rip|amzn|nf|netflix|dsnp|hmax|atvp|hulu'),
				('hdtv', r'hdtv|pdtv|dsr|tv ?rip|sdtv'), ('dvd', r'dvd|dvd ?rip|dvd ?scr'), ('cam', r'cam|hdcam|telesync|hdts|ts|telecine|tc'))
cuts = r'extended|unrated|uncut|theatrical|directors? cut|remastered|imax'
keep_days = 14

def run(player):
	"""Called in its own thread once playback has started. Never raises"""
	try:
		mode, language = settings.subtitles_auto(), settings.subtitles_language()
		if not mode: return
		# give Kodi a moment to read the streams of the video
		kodi_utils.sleep(2000)
		if not _still_playing(player): return
		streams = _streams()
		if mode == 2:
			audio = _language(streams.get('currentaudiostream') or {})
			if not audio or audio == _kodi_code(language): return
		if _use_included(player, streams, language): return
		_use_downloaded(player, language)
	except Exception as e: kodi_utils.logger('subtitles', severity='medium', notify=False, error_message=str(e))

def _still_playing(player):
	return player._owns_playback_session() and player.isPlayingVideo()

def _streams():
	return kodi_utils.jsonrpc_player_properties(('subtitles', 'currentsubtitle', 'subtitleenabled', 'currentaudiostream')) or {}

def _kodi_code(language):
	return {'pb': 'pt', 'zt': 'zh'}.get(language, language)

def _language(stream):
	return kodi_utils.two_letter_language((stream.get('language') or '').split('-')[0])

def _use_included(player, streams, language):
	matches = []
	for stream in streams.get('subtitles') or []:
		name = (stream.get('name') or '').lower()
		# forced ones only cover foreign speech
		if _language(stream) != _kodi_code(language) or stream.get('isforced') or re.search(r'forced|signs|songs|commentary', name): continue
		brazilian = bool(re.search(r'brazil|brasil|pt-br', '%s %s' % (name, (stream.get('language') or '').lower())))
		matches.append((language in ('pb', 'pt') and brazilian != (language == 'pb'), bool(stream.get('isimpaired')) or 'sdh' in name, stream['index']))
	if not matches: return False
	index = min(matches)[2]
	if (streams.get('currentsubtitle') or {}).get('index') != index: player.setSubtitleStream(index)
	player.showSubtitles(True)
	return True

def _use_downloaded(player, language):
	language_name = settings.subtitles_language_name()
	is_episode = player.media_type == 'episode'
	season, episode = (int(player.season), int(player.episode)) if is_episode else (None, None)
	source, release = settings.subtitles_source(), player.playing_filename or ''
	unique = crc32(('%s|%s|%s' % (source, language, release)).encode('utf-8'))
	filename = '%s%s_%08x.%s.srt' % (player.imdb_id, '_S%02dE%02d' % (season, episode) if is_episode else '', unique, _kodi_code(language))
	path, found_by, errors = os.path.join(subtitles_folder(), filename), 'Saved', []
	remaining = None
	if not player.imdb_id: return
	if not os.path.exists(path):
		content = None
		for provider_class in providers(source):
			try:
				provider = provider_class()
				results = rank(provider.search(player.imdb_id, season, episode, language), release, player.total_time)
				for item in results[:provider.max_attempts]:
					content = _clean(provider.download(item['id']))
					if content: break
				if content:
					found_by, remaining = provider.name, getattr(provider, 'remaining', None)
					break
			except Exception as e:
				kodi_utils.logger('subtitles %s' % provider_class.name, severity='medium', notify=False, error_message=str(e))
				errors.append(str(e) if type(e).__name__ == 'OpenSubtitlesError' else '%s could not be reached' % provider_class.name)
		if not content:
			if _still_playing(player): kodi_utils.notification(errors[0] if errors else 'No %s subtitles found' % language_name, 4000)
			return
		save(path, content)
	# a search can outlast a short playback
	if not _still_playing(player): return
	player.setSubtitles(path)
	player.showSubtitles(True)
	notify(language_name, found_by, remaining)

def subtitles_folder():
	return os.path.join(kodi_utils.addon_profile(), 'subtitles')

def save(path, content):
	folder = subtitles_folder()
	_remove_old(folder)
	os.makedirs(folder, exist_ok=True)
	with open(path, 'w', encoding='utf-8', newline='') as f: f.write(content)

def notify(language_name, found_by, remaining):
	"""remaining: OpenSubtitles downloads left today, None if nothing was downloaded there"""
	limit = settings.subtitles_notify_below()
	if limit is None:
		left = '' if remaining is None else ', %s left today' % remaining
		kodi_utils.notification('%s Subtitles (%s%s)' % (language_name, found_by, left), 3000)
	elif remaining is not None and remaining < limit:
		kodi_utils.notification('%s OpenSubtitles download%s left today' % (remaining or 'No', '' if remaining == 1 else 's'), 4000)

def providers(source):
	"""In the order to use them"""
	from apis.subtitledb_api import SubtitleDB
	from apis.opensubtitles_api import OpenSubtitles
	# without an account TheSubtitleDB has nothing to fall back to
	if source == 3 and not OpenSubtitles().username: return (SubtitleDB,)
	return {0: (SubtitleDB,), 1: (OpenSubtitles,), 2: (OpenSubtitles, SubtitleDB), 3: (SubtitleDB, OpenSubtitles)}[source]

def _clean(content):
	"""Text of the subtitle, or None if it isn't one (such as an error page)"""
	try: text = content.decode('utf-8-sig')
	except UnicodeDecodeError: text = content.decode('cp1252', 'replace')
	return text if '-->' in text else None

def _remove_old(folder):
	try:
		for name in os.listdir(folder):
			path = os.path.join(folder, name)
			if name.endswith('.srt') and os.path.getmtime(path) < time.time() - keep_days * 86400: os.remove(path)
	except: pass

def rank(results, release, total_time):
	"""Best first. Subtitles made for the same kind of release (BluRay, WEB...) are the ones most likely in sync"""
	wanted = _describe(release)
	def _score(item):
		found, score = _describe(item['release']), 0
		if wanted['type'] and found['type']: score += 4 if wanted['type'] == found['type'] else -4
		if wanted['group'] and wanted['group'] in found['words']: score += 4
		if wanted['resolution'] and wanted['resolution'] == found['resolution']: score += 1
		if wanted['cuts'] != found['cuts']: score -= 3
		score += len(wanted['words'] & found['words']) / (len(wanted['words'] | found['words']) or 1)
		if item['duration'] and total_time and not total_time * 0.75 <= item['duration'] <= total_time + 60: score -= 6
		if item['cues'] is not None and item['cues'] < 50: score -= 6
		if item['machine']: score -= 5
		if item['hearing_impaired']: score -= 0.5
		return score
	return sorted(results, key=_score, reverse=True)

def same_release(release, playing):
	"""Likely in sync: from the same group and kind of release"""
	found, wanted = _describe(release), _describe(playing)
	return bool(wanted['group'] and wanted['type']) and all(found[i] == wanted[i] for i in ('group', 'type', 'cuts'))

def _describe(release):
	name = re.sub(r'\.(mkv|mp4|avi|srt|ts|m2ts)$', '', release.lower().strip())
	group = re.search(r'-([a-z0-9]+)(?:\[[^\]]*\])?$', name)
	text = re.sub(r'[^a-z0-9]+', ' ', name)
	resolution = re.search(r'\b(2160|1080|720|480)p?\b', text)
	return {'type': next((i for i, pattern in release_types if re.search(r'\b(?:%s)\b' % pattern, text)), None), 'words': set(text.split()),
			'group': group.group(1) if group and group.group(1) not in ('dl', 'ray', 'rip', 'hd') else None, 'resolution': resolution.group(1) if resolution else None,
			'cuts': set(re.findall(r'\b(?:%s)\b' % cuts, text))}

def test_opensubtitles():
	from apis.opensubtitles_api import OpenSubtitles, OpenSubtitlesError
	kodi_utils.show_busy_dialog()
	try:
		opensubtitles = OpenSubtitles()
		user = opensubtitles.login()
		try: user = dict(user, **opensubtitles.user_info())
		except: pass
		heading, text = 'Connected', 'Your OpenSubtitles account works.'
		if user.get('allowed_downloads') is not None: text += '[CR]Downloads allowed per day: [B]%s[/B]' % user['allowed_downloads']
		if user.get('remaining_downloads') is not None: text += '[CR]Left today: [B]%s[/B]' % user['remaining_downloads']
	except OpenSubtitlesError as e: heading, text = 'Connection Failed', str(e)
	except Exception as e:
		kodi_utils.logger('test_opensubtitles', severity='medium', notify=False, error_message=str(e))
		heading, text = 'Connection Failed', 'OpenSubtitles could not be reached.'
	finally: kodi_utils.hide_busy_dialog()
	kodi_utils.ok_dialog(heading=heading, text=text)
