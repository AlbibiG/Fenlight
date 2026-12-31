# -*- coding: utf-8 -*-
"""Subtitles from OpenSubtitles.com, with the user's own account. Each download counts towards the account's daily limit"""
import json
import requests
from hashlib import sha256
from caches.settings_cache import get_setting, set_setting

# Fen Light's own key. OpenSubtitles wants one key per app, not one per user
api_key = 'svefIfXgaG5aowNS6FgTMSww2WWYW0eT'
default_host, timeout = 'api.opensubtitles.com', 15
languages = {'pb': 'pt-br', 'pt': 'pt-pt', 'zh': 'zh-cn', 'zt': 'zh-tw'}

class OpenSubtitlesError(Exception):
	"""The message is shown to the user"""

class OpenSubtitles:
	name, max_attempts = 'OpenSubtitles', 1

	def __init__(self):
		self.username, self.password = self._setting('username'), self._setting('password')
		self.account = sha256('|'.join((api_key, self.username, self.password)).encode('utf-8')).hexdigest()
		self.token, self.host = None, default_host
		# downloads left today, known after a download
		self.remaining = None
		try:
			session = json.loads(self._setting('session'))
			if session['account'] == self.account: self.token, self.host = session['token'], session['host']
		except: pass

	def search(self, imdb_id, season, episode, language, query='', year=0):
		"""By query, the title of the movie or show, only without an imdb_id"""
		language = languages.get(language, language)
		# ids without tt and leading zeros, and sorted lowercase params, or it answers with a redirect
		params = {'ai_translated': 'exclude', 'languages': language, 'machine_translated': 'exclude', 'order_by': 'download_count', 'order_direction': 'desc'}
		if imdb_id: params['imdb_id' if season is None else 'parent_imdb_id'] = int(imdb_id.replace('tt', ''))
		else:
			params['query'] = query.lower()
			if year: params['year'] = year
		if season is not None: params.update({'season_number': season, 'episode_number': episode})
		data = self._call('GET', 'subtitles', params=dict(sorted(params.items()))).get('data') or []
		results = []
		for item in data:
			details = item['attributes']
			files = details.get('files') or []
			# more than one file means it was split for CDs
			if len(files) != 1 or details.get('foreign_parts_only') or (details.get('language') or '').lower() != language: continue
			results.append({'id': files[0]['file_id'], 'release': details.get('release') or files[0].get('file_name') or '', 'duration': None, 'cues': None,
							'hearing_impaired': details.get('hearing_impaired'), 'rating': details.get('ratings'), 'machine': details.get('ai_translated') or details.get('machine_translated')})
		return results

	def download(self, subtitle_id):
		if not self.token: self.login()
		data = self._call('POST', 'download', body={'file_id': subtitle_id, 'sub_format': 'srt'})
		link, self.remaining = data.get('link'), data.get('remaining')
		if not link: raise OpenSubtitlesError('OpenSubtitles did not give a download link')
		response = requests.get(link, headers={'User-Agent': self._user_agent()}, timeout=timeout)
		response.raise_for_status()
		return response.content

	def login(self):
		if not self.username or not self.password: raise OpenSubtitlesError('Add your OpenSubtitles username and password in the Accounts settings')
		self.token, self.host = None, default_host
		data = self._call('POST', 'login', body={'username': self.username, 'password': self.password})
		self.token, self.host = data['token'], data.get('base_url') or default_host
		set_setting('opensubtitles.session', json.dumps({'account': self.account, 'token': self.token, 'host': self.host}))
		return data.get('user') or {}

	def user_info(self):
		return self._call('GET', 'infos/user').get('data') or {}

	def _call(self, method, path, params=None, body=None, retry=True):
		headers = {'Api-Key': api_key, 'User-Agent': self._user_agent(), 'Accept': 'application/json'}
		if self.token: headers['Authorization'] = 'Bearer %s' % self.token
		response = requests.request(method, 'https://%s/api/v1/%s' % (self.host, path), params=params, json=body, headers=headers, timeout=timeout)
		status = response.status_code
		if status == 401 and path == 'login': raise OpenSubtitlesError('OpenSubtitles did not accept the username or password')
		if status == 401 and self.token and retry:
			# logins expire after a day
			self.login()
			return self._call(method, path, params, body, retry=False)
		if status == 401: raise OpenSubtitlesError('OpenSubtitles needs a username and password')
		if status == 403: raise OpenSubtitlesError('OpenSubtitles refused the request. Check for a Fen Light update')
		if status == 406:
			# also used for files that can't be downloaded
			try: data = response.json()
			except ValueError: data = {}
			if 'remaining' in data or any(i in str(data.get('message')).lower() for i in ('quota', 'allowed')):
				raise OpenSubtitlesError('Your OpenSubtitles daily download limit is reached')
			raise OpenSubtitlesError('OpenSubtitles could not provide this subtitle')
		if status == 429: raise OpenSubtitlesError('OpenSubtitles is busy, try again shortly')
		if status >= 400: raise OpenSubtitlesError('OpenSubtitles error %s' % status)
		return response.json()

	def _setting(self, name):
		value = get_setting('fenlight.opensubtitles.%s' % name, '')
		return '' if value in (None, 'empty_setting') else value.strip()

	def _user_agent(self):
		from modules.kodi_utils import addon_version
		return 'Fen Light v%s' % addon_version()
