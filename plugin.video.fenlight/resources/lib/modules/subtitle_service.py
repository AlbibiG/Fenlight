# -*- coding: utf-8 -*-
"""
Fen Light as a subtitle service for Kodi's own "Download subtitles" window, for anything that plays. Kodi opens the add-on with
action=search or manualsearch to fill the window, and with the url of the chosen item to get the path of its file.
"""
import os
import re
from concurrent.futures import ThreadPoolExecutor
from zlib import crc32
import xbmc
from apis.opensubtitles_api import OpenSubtitles, OpenSubtitlesError
from apis.subtitledb_api import SubtitleDB
from modules import kodi_utils, settings, subtitles

actions = ('search', 'manualsearch', 'download')

def run(params, handle):
	items = []
	try: items = _download(params) if params['action'] == 'download' else _search(params)
	except OpenSubtitlesError as e: kodi_utils.notification(str(e), 4000)
	except Exception as e:
		kodi_utils.logger('subtitle_service', severity='medium', notify=False, error_message=str(e))
		kodi_utils.notification('Subtitles could not be reached', 4000)
	# Kodi waits for this, also when there is nothing
	kodi_utils.add_items(handle, items)
	kodi_utils.end_directory(handle, cacheToDisc=False)

def _search(params):
	video = _manual(params['searchstring']) if params['action'] == 'manualsearch' else _playing()
	source, has_account = settings.subtitles_source(), bool(OpenSubtitles().username)
	if source == 1 and not has_account: raise OpenSubtitlesError('Add your OpenSubtitles username and password in the Accounts settings')
	providers = [i for i in subtitles.providers(source) if i is SubtitleDB or has_account]
	# TheSubtitleDB only knows IMDb ids
	if not video['imdb_id']: providers = [i for i in providers if i is OpenSubtitles]
	if not providers: raise OpenSubtitlesError('TheSubtitleDB can not search by name' if has_account else 'Searching by name needs an OpenSubtitles account')
	languages = _languages(params)
	def _find(task):
		(code, name), provider = task
		extra = {} if provider is SubtitleDB else {'query': video['query'], 'year': video['year']}
		try: return [dict(i, provider=provider.name) for i in provider().search(video['imdb_id'], video['season'], video['episode'], code, **extra)]
		except Exception as e:
			kodi_utils.logger('subtitles %s' % provider.name, severity='medium', notify=False, error_message=str(e))
			return e
	tasks = [(language, provider) for language in languages for provider in providers]
	with ThreadPoolExecutor(4) as pool: found = list(pool.map(_find, tasks))
	errors = [i for i in found if isinstance(i, Exception)]
	if len(errors) == len(found): raise errors[0]
	items = []
	# all of the preferred source first, then the other one
	for (language, _), results in zip(tasks, found):
		if isinstance(results, Exception): continue
		items.extend(_listing(i, language, video['release']) for i in subtitles.rank(results, video['release'], video['total_time']))
	return items

def _listing(item, language, release):
	code, name = language
	listitem = kodi_utils.make_listitem()
	listitem.setLabel(name)
	listitem.setLabel2('[%s] %s' % (item['provider'], item['release'] or 'Unknown release'))
	# Kodi's window reads the stars from the icon and the flag from the thumb
	listitem.setArt({'icon': str(int(round((item.get('rating') or 0) / 2.0))), 'thumb': subtitles._kodi_code(code)})
	listitem.setProperties({'sync': 'true' if subtitles.same_release(item['release'], release) else 'false', 'hearing_imp': 'true' if item['hearing_impaired'] else 'false'})
	return kodi_utils.build_url({'action': 'download', 'provider': item['provider'], 'id': item['id'], 'language': code, 'language_name': name}), listitem, False

def _download(params):
	provider_class = next(i for i in (OpenSubtitles, SubtitleDB) if i.name == params['provider'])
	folder = subtitles.subtitles_folder()
	unique = crc32(('%s|%s' % (params['provider'], params['id'])).encode('utf-8'))
	path = os.path.join(folder, 'chosen_%08x.%s.srt' % (unique, subtitles._kodi_code(params['language'])))
	if not os.path.exists(path):
		provider = provider_class()
		content = subtitles._clean(provider.download(int(params['id']) if provider_class is OpenSubtitles else params['id']))
		if not content: raise OpenSubtitlesError('This subtitle could not be used. Choose another')
		subtitles.save(path, content)
		subtitles.notify(params['language_name'], provider.name, getattr(provider, 'remaining', None))
	listitem = kodi_utils.make_listitem()
	listitem.setLabel(params['language_name'])
	return [(path, listitem, False)]

def _playing():
	player = xbmc.Player()
	info = player.getVideoInfoTag()
	try: total_time = player.getTotalTime()
	except: total_time = 0
	imdb_id, season, episode = info.getIMDBNumber() or '', info.getSeason(), info.getEpisode()
	is_episode = info.getMediaType() == 'episode' or (season >= 0 and episode > 0)
	from_fenlight = bool(kodi_utils.get_property('fenlight.playback_session_id'))
	# other add-ons can give the id of the episode here, but the id of the show is needed
	if not re.match(r'tt\d+$', imdb_id) or (is_episode and not from_fenlight): imdb_id = ''
	release = kodi_utils.get_property('subs.player_filename') if from_fenlight else ''
	title = info.getTVShowTitle() if is_episode else info.getTitle()
	return {'imdb_id': imdb_id, 'season': season if is_episode else None, 'episode': episode if is_episode else None, 'total_time': total_time,
			'release': release or kodi_utils.get_infolabel('Player.Filename'), 'query': title or kodi_utils.get_infolabel('Player.Title'), 'year': 0 if is_episode else info.getYear()}

def _manual(text):
	playing = _playing()
	numbers = re.search(r'\bs(\d{1,2}) ?e(\d{1,3})\b|\b(\d{1,2})x(\d{1,3})\b', text, re.I)
	season, episode = [int(i) for i in numbers.groups() if i] if numbers else (None, None)
	query = text[:numbers.start()] if numbers else text
	return dict(playing, imdb_id='', season=season, episode=episode, query=query.strip() or playing['query'], year=0)

def _languages(params):
	"""The languages in Kodi's settings as (code, Kodi's name), the preferred one first. The one of Automatic Subtitles if none can be used"""
	from caches.settings_cache import default_setting_values
	codes = {name.lower(): code for code, name in default_setting_values('subtitles.language')['settings_options'].items()}
	codes.update({'chinese': 'zh', 'chinese (simple)': 'zh'})
	names = [i.strip() for i in params.get('languages', '').split(',') if i.strip()]
	names.sort(key=lambda i: i != params.get('preferredlanguage'))
	found = {}
	for name in names:
		code = codes.get(name.lower()) or kodi_utils.two_letter_language(name)
		if code: found.setdefault(code, name)
	return list(found.items()) or [(settings.subtitles_language(), settings.subtitles_language_name())]
