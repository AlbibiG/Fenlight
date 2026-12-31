# -*- coding: utf-8 -*-
"""
When the recap, intro and credits of an episode start and end, from IntroDB and TheIntroDB.
Only the show's IMDb id, season and episode are sent. Neither needs an account.
"""
import requests
from threading import Thread

timeout = (3.05, 6)

def get_segments(imdb_id, season, episode):
	"""{'recap': (start, end) or None, 'intro': (start, end) or None, 'credits': start or None}, in seconds. IntroDB is preferred, TheIntroDB fills the gaps"""
	params, results = {'imdb_id': imdb_id, 'season': season, 'episode': episode}, {}
	def _fetch(name, url, parse):
		try:
			response = requests.get(url, params=params, timeout=timeout)
			if response.status_code == 200: results[name] = parse(response.json())
		except: pass
	threads = [Thread(target=_fetch, args=args) for args in (('introdb', 'https://api.introdb.app/segments', _parse_introdb),
															('theintrodb', 'https://api.theintrodb.org/v4/media', _parse_theintrodb))]
	[i.start() for i in threads]
	[i.join() for i in threads]
	ordered = [results[i] for i in ('introdb', 'theintrodb') if i in results]
	return {key: next((i[key] for i in ordered if i[key]), None) for key in ('recap', 'intro', 'credits')}

def _parse_introdb(data):
	return {'recap': _segment(data.get('recap')), 'intro': _segment(data.get('intro')), 'credits': _seconds((data.get('outro') or {}).get('start_ms'))}

def _parse_theintrodb(data):
	# lists, which can hold empty entries
	first = lambda key: next((i for i in map(_segment, data.get(key) or []) if i), None)
	credits_data = next(iter(data.get('credits') or []), None) or {}
	return {'recap': first('recap'), 'intro': first('intro'), 'credits': _seconds(credits_data.get('start_ms'))}

def _seconds(value):
	return None if value is None else float(value) / 1000

def _segment(segment):
	if not segment: return None
	# no start means from the very beginning
	start, end = _seconds(segment.get('start_ms')) or 0.0, _seconds(segment.get('end_ms'))
	# very short or long ones are mistakes
	return (start, end) if end and 5 <= end - start <= 600 else None
