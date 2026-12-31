# -*- coding: utf-8 -*-
"""Subtitles from TheSubtitleDB. No account needed"""
import requests

base_url, headers, timeout = 'https://api.thesubtitledb.org/v1/by-imdb/%s', {'User-Agent': 'Fen Light'}, 15

class SubtitleDB:
	name, max_attempts = 'TheSubtitleDB', 3

	def search(self, imdb_id, season, episode, language):
		url = base_url % imdb_id
		if season is not None: url += '/season/%s/episode/%s' % (season, episode)
		items, total = [], 1
		while len(items) < min(total, 200):
			response = requests.get(url, params={'lang': language, 'format': 'srt', 'limit': 100, 'offset': len(items)}, headers=headers, timeout=timeout)
			if response.status_code == 404: break
			response.raise_for_status()
			data = response.json()['subtitles']
			if not data['items']: break
			items.extend(data['items'])
			total = data['total']
		return [{'id': i['download_url'], 'release': i['release_name'] or '', 'duration': i['duration_s'], 'cues': i['cues'], 'hearing_impaired': i['hearing_impaired'],
				'machine': bool(i['ai'] or i['ai_transcribed'])} for i in items if i['language'] == language]

	def download(self, subtitle_id):
		response = requests.get(subtitle_id, headers=headers, timeout=timeout)
		response.raise_for_status()
		return response.content
