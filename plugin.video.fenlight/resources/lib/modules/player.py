import time
import xbmc
from threading import Thread
from uuid import uuid4
from modules import kodi_utils as ku, settings as st, watched_status as ws
from modules.utils import format_timestamp

class FenLightPlayer(xbmc.Player):
    def __init__ (self):
        xbmc.Player.__init__(self)

    def run(self, url=None, obj=None):
        self.playback_session_id = uuid4().hex
        ku.hide_busy_dialog()
        self.clear_playback_properties(force=True)
        if not url: return self.run_error()
        try: return self.play_video(url, obj)
        except: return self.run_error()

    def create_params(self, extra_params=None):
        params = {
            'media_type': self.media_type,
            'tmdb_id': self.tmdb_id, 
            'curr_time': self.curr_time, 
            'total_time': self.total_time, 
            'title': self.title, 
            'season': self.season if self.media_type == 'episode' else None, 
            'episode': self.episode if self.media_type == 'episode' else None,
            'year': self.year, 
            'tvdb_id': self.tvdb_id
        }
        if extra_params:
            params.update(extra_params)
        return params

    def play_video(self, url, obj):
        self.set_constants(url, obj)
        ku.volume_checker()
        self.play(self.url, self.make_listing())
        if not self.is_generic:
            self.check_playback_start()
            if self.playback_successful: self.monitor()
            else:
                self.sources_object.playback_successful = self.playback_successful
                self.sources_object.cancel_all_playback = self.cancel_all_playback
                if self.cancel_all_playback: self.kill_dialog()
                self.stop()
            try: del self.kodi_monitor
            except: pass

    def check_playback_start(self):
        import xbmc
        resolve_percent = 0
        while self.playback_successful is None:
            ku.hide_busy_dialog()
            if not self.sources_object.progress_dialog: self.playback_successful = True
            elif self.sources_object.progress_dialog.skip_resolved(): self.playback_successful = False
            elif self.sources_object.progress_dialog.iscanceled() or self.kodi_monitor.abortRequested(): self.cancel_all_playback, self.playback_successful = True, False
            elif resolve_percent >= 100: self.playback_successful = False
            elif ku.get_visibility('Window.IsTopMost(okdialog)'):
                ku.execute_builtin('SendClick(okdialog, 11)')
                self.playback_successful = False
            elif self.isPlayingVideo():
                try:
                    if self.getTotalTime() not in ('0.0', '', 0.0, None) and ku.get_visibility('Window.IsActive(fullscreenvideo)'): self.playback_successful = True
                except: pass
            resolve_percent = round(resolve_percent + 26.0/100, 1)
            self.sources_object.progress_dialog.update_resolver(percent=resolve_percent)
            ku.sleep(50)

    def playback_close_dialogs(self):
        self.sources_object.playback_successful = True
        self.kill_dialog()
        ku.sleep(200)
        ku.close_all_dialog()

    def monitor(self):
        history_worker, media_started = None, None
        try:
            ensure_dialog_dead, total_check_time = False, 0
            from modules import playback_queue
            if self.media_type == 'episode':
                play_random_continual = self.sources_object.random_continual
                play_random = self.sources_object.random
                disable_autoplay_next_episode = self.sources_object.disable_autoplay_next_episode
                if disable_autoplay_next_episode: ku.notification('Scrape with Custom Values - Autoplay Next Episode Cancelled', 4500)
                if any((play_random_continual, play_random, disable_autoplay_next_episode)): self.autoplay_nextep, self.autoscrape_nextep = False, False
                else: self.autoplay_nextep, self.autoscrape_nextep = self.sources_object.autoplay_nextep, self.sources_object.autoscrape_nextep
            else: play_random_continual, self.autoplay_nextep, self.autoscrape_nextep = False, False, False
            self.default_autoplay_nextep, self.default_autoscrape_nextep = self.autoplay_nextep, self.autoscrape_nextep
            self.queue_mode_override = False
            if playback_queue.has_items() and not any((self.autoplay_nextep, self.autoscrape_nextep)):
                self.set_queue_mode_override(playback_queue.peek())
            while total_check_time <= 30 and not ku.get_visibility('Window.IsActive(fullscreenvideo)'):
                ku.sleep(100)
                total_check_time += 0.10
            try: self.total_time, self.curr_time = self.getTotalTime(), self.getTime()
            except: self.total_time, self.curr_time = 0, 0
            self.start_segments_lookup()
            # read by Sources to tell whether anyone touched the remote during this playback
            ku.set_property('fenlight.playback_started', str(time.time()))
            if not getattr(self.sources_object, 'background', False): ku.clear_property('fenlight.still_watching_count')
            if st.watched_indicators() not in (0, 1):
                media_started = format_timestamp(offset=st.utc_offset())
                params = self.create_params({'started' : media_started})
                history_worker = ws.PlaybackHistoryWorker(params)
            ku.hide_busy_dialog()
            ku.sleep(1000)

            while self.isPlayingVideo() and self._owns_playback_session():
                try:
                    try: self.total_time, self.curr_time = self.getTotalTime(), self.getTime()
                    except: ku.sleep(250); continue
                    if not ensure_dialog_dead:
                        ensure_dialog_dead = True
                        self.playback_close_dialogs()
                        if st.subtitles_auto():
                            from modules.subtitles import run as run_subtitles
                            Thread(target=run_subtitles, args=(self,)).start()
                    ku.sleep(1000)
                    self.current_point = round(float(self.curr_time/self.total_time * 100), 1)
                    if history_worker:
                        params = self.create_params({'started': media_started})
                        history_worker.update(params)
                    if self.skip_intro: self.check_skip()
                    queue_has_items = playback_queue.has_items()
                    if queue_has_items and not any((self.autoplay_nextep, self.autoscrape_nextep)):
                        self.set_queue_mode_override(playback_queue.peek())
                        self.nextep_info_gathered = False
                    elif not queue_has_items and self.queue_mode_override:
                        self.autoplay_nextep, self.autoscrape_nextep = self.default_autoplay_nextep, self.default_autoscrape_nextep
                        self.queue_mode_override, self.nextep_info_gathered = False, False
                    if self.current_point >= 90:
                        if play_random_continual and not queue_has_items: self.run_random_continual(); break
                        if not self.media_marked: self.media_watched_marker()
                    if self.autoplay_nextep or self.autoscrape_nextep:
                        if not self.nextep_info_gathered and self.segments_ready: self.info_next_ep()
                        if self.nextep_info_gathered and round(self.total_time - self.curr_time) <= self.start_prep: self.run_next_ep(); break
                except: pass
            # playback reached the end before the next item was prepared (e.g. the user skipped to the end)
            playback_ended = not self.nextep_started and self.wait_for_playback_end()
            if playback_ended: self.current_point = 100.0
            if playback_ended and (self.autoplay_nextep or self.autoscrape_nextep):
                if not self.nextep_info_gathered: self.info_next_ep()
                self.run_next_ep()
            ku.hide_busy_dialog()
            if not self.media_marked: self.media_watched_marker()
            self.clear_playback_properties()
            self.clear_playing_item()
        except:
            ku.hide_busy_dialog()
            self.sources_object.playback_successful = False
            self.sources_object.cancel_all_playback = True
            return self.kill_dialog()
        finally:
            if history_worker:
                try: history_worker.close(self.create_params({'started': media_started}))
                except: history_worker.close()

    def make_listing(self):
        listitem = ku.make_listitem()
        listitem.setPath(self.url)
        listitem.setContentLookup(False)
        if self.is_generic:
            info_tag = listitem.getVideoInfoTag()
            info_tag.setMediaType('video')
            info_tag.setFilenameAndPath(self.url)
        else:
            self.tmdb_id, self.imdb_id, self.tvdb_id = self.meta_get('tmdb_id', ''), self.meta_get('imdb_id', ''), self.meta_get('tvdb_id', '')
            self.media_type, self.title, self.year = self.meta_get('media_type'), self.meta_get('title'), self.meta_get('year')
            self.season, self.episode = self.meta_get('season', ''), self.meta_get('episode', '')
            self.auto_resume = st.auto_resume(self.media_type)
            poster = self.meta_get('poster') or ku.get_icon('box_office')
            fanart = self.meta_get('fanart') or ku.get_addon_fanart()
            clearlogo = self.meta_get('clearlogo') or ''
            duration, plot, genre, trailer, mpaa = self.meta_get('duration'), self.meta_get('plot'), self.meta_get('genre', ''), self.meta_get('trailer'), self.meta_get('mpaa')
            rating, votes = self.meta_get('rating'), self.meta_get('votes')
            premiered, studio, tagline = self.meta_get('premiered'), self.meta_get('studio', ''), self.meta_get('tagline')
            director, writer, cast, country = self.meta_get('director', ''), self.meta_get('writer', ''), self.meta_get('cast', []), self.meta_get('country', '')
            listitem.setLabel(self.title)
            if self.media_type == 'movie':
                listitem.setArt({'poster': poster, 'fanart': fanart, 'icon': poster, 'clearlogo': clearlogo})
                info_tag = listitem.getVideoInfoTag()
                info_tag.setMediaType('movie'), info_tag.setTitle(self.title), info_tag.setOriginalTitle(self.meta_get('original_title')), info_tag.setPlot(plot)
                info_tag.setYear(int(self.year)), info_tag.setRating(rating), info_tag.setVotes(votes), info_tag.setMpaa(mpaa)
                info_tag.setDuration(duration), info_tag.setCountries(country), info_tag.setTrailer(trailer), info_tag.setPremiered(premiered)
                info_tag.setTagLine(tagline), info_tag.setStudios(studio), info_tag.setIMDBNumber(self.imdb_id), info_tag.setGenres(genre)
                info_tag.setWriters(writer), info_tag.setDirectors(director), info_tag.setUniqueIDs({'imdb': self.imdb_id, 'tmdb': str(self.tmdb_id)})
                info_tag.setCast([ku.kodi_actor()(name=item['name'], role=item['role'], thumbnail=item['thumbnail']) for item in cast])
            else:
                listitem.setArt({'poster': poster, 'fanart': fanart, 'icon': poster, 'clearlogo': clearlogo, 'tvshow.poster': poster, 'tvshow.clearlogo': clearlogo})
                info_tag = listitem.getVideoInfoTag()
                info_tag.setMediaType('episode'), info_tag.setTitle(self.meta_get('ep_name')), info_tag.setOriginalTitle(self.meta_get('original_title'))
                info_tag.setTvShowTitle(self.title), info_tag.setTvShowStatus(self.meta_get('status')), info_tag.setSeason(self.season), info_tag.setEpisode(self.episode)
                info_tag.setPlot(plot), info_tag.setYear(int(self.year)), info_tag.setRating(rating), info_tag.setVotes(votes)
                info_tag.setMpaa(mpaa), info_tag.setDuration(duration), info_tag.setTrailer(trailer), info_tag.setFirstAired(premiered)
                info_tag.setStudios(studio), info_tag.setIMDBNumber(self.imdb_id), info_tag.setGenres(genre), info_tag.setWriters(writer)
                info_tag.setDirectors(director), info_tag.setUniqueIDs({'imdb': self.imdb_id, 'tmdb': str(self.tmdb_id), 'tvdb': str(self.tvdb_id)})
                info_tag.setCast([ku.kodi_actor()(name=item['name'], role=item['role'], thumbnail=item['thumbnail']) for item in cast])
                info_tag.setFilenameAndPath(self.url)
            self.set_resume_point(listitem)
            self.set_playback_properties()
        return listitem

    def media_watched_marker(self, force_watched=False):
        self.media_marked = True
        try:
            if self.current_point >= 90 or force_watched:
                watched_func = ws.mark_movie if self.media_type == 'movie' else ws.mark_episode
                params = self.create_params({
                    'action': 'mark_as_watched', 
                    'from_playback': 'true'
                })
                Thread(target=self.run_media_progress, args=(watched_func, params)).start()
            else:
                ku.clear_property('fenlight.random_episode_history')
                if self.current_point >= 5:
                    params = self.create_params({
                        'action': 'set_bookmark', 
                        'from_playback': 'true'})
                    Thread(target=self.run_media_progress, args=(ws.set_bookmark, params)).start()
        except Exception as e:
            ku.logger('media_watched_marker', severity='medium', error_message=str(e))

    def run_media_progress(self, function, params):
        try: function(params)
        except: pass

    def set_queue_mode_override(self, queue_item):
        # follow the autoplay setting of the queued item's media type, otherwise scrape ahead and show the results
        media_type = ((queue_item or {}).get('params') or {}).get('media_type') or 'movie'
        if st.auto_play(media_type): self.autoplay_nextep = True
        else: self.autoscrape_nextep = True
        self.queue_mode_override = True

    def onPlayBackEnded(self):
        self.set_playback_end_state('ended')

    def onPlayBackStopped(self):
        self.set_playback_end_state('stopped')

    def set_playback_end_state(self, state):
        if self._owns_playback_session(): ku.set_property('fenlight.playback_end_state', '%s|%s' % (self.playback_session_id, state))

    def wait_for_playback_end(self):
        return ku.playback_ended(self.playback_session_id)

    def run_next_ep(self):
        self.nextep_started = True
        from modules import playback_queue
        queue_item = playback_queue.peek()
        if queue_item:
            if not self.media_marked: self.media_watched_marker(force_watched=True)
            play_type = self.nextep_settings['play_type']
            params = dict(queue_item['params'], background='true', play_type=play_type,
                        nextep_settings=self.nextep_settings, queue_id=queue_item['queue_id'])
            if play_type == 'autoscrape_nextep': params['prescrape'] = 'false'
            from modules.sources import Sources
            Sources().playback_prep(params)
            return
        if not any((self.default_autoplay_nextep, self.default_autoscrape_nextep)): return
        from modules.episode_tools import EpisodeTools
        if not self.media_marked: self.media_watched_marker(force_watched=True)
        EpisodeTools(self.meta, self.nextep_settings).auto_nextep()

    def run_random_continual(self):
        from modules.episode_tools import EpisodeTools
        if not self.media_marked: self.media_watched_marker(force_watched=True)
        EpisodeTools(self.meta).play_random_continual(False)

    def set_resume_point(self, listitem):
        if self.playback_percent > 0.0: listitem.setProperty('StartPercent', str(self.playback_percent))

    def info_next_ep(self):
        self.nextep_info_gathered = True
        try:
            play_type = 'autoplay_nextep' if self.autoplay_nextep else 'autoscrape_nextep'
            nextep_settings = st.auto_nextep_settings(play_type)
            credits_start = self.credits_start() if nextep_settings['use_credits'] else None
            if credits_start: window_time = round(self.total_time - credits_start)
            else:
                final_chapter = self.final_chapter() if nextep_settings['use_chapters'] else None
                percentage = 100 - final_chapter if final_chapter else nextep_settings['window_percentage']
                window_time = round((percentage/100) * self.total_time)
            use_window = nextep_settings['alert_method'] == 0
            default_action = nextep_settings['default_action']
            self.start_prep = nextep_settings['scraper_time'] + window_time
            self.nextep_settings = {'use_window': use_window, 'window_time': window_time, 'default_action': default_action, 'play_type': play_type}
        except: pass

    def start_segments_lookup(self):
        """Look up when the recap, intro and credits are, without holding up playback"""
        if self.media_type != 'episode' or not self.imdb_id: return
        self.skip_intro = st.skip_intro()
        use_credits = (self.autoplay_nextep and st.use_credits_timing('autoplay')) or (self.autoscrape_nextep and st.use_credits_timing('autoscrape'))
        if not self.skip_intro and not use_credits: return
        def _lookup():
            try:
                from apis.introdb_api import get_segments
                self.segments = get_segments(self.imdb_id, self.season, self.episode)
            except Exception as e: ku.logger('segments_lookup', severity='medium', notify=False, error_message=str(e))
            finally: self.segments_ready = True
        self.segments_ready = False
        Thread(target=_lookup).start()

    def segments_to_skip(self):
        """[(label, start, end)] of the recap and intro, as chosen in settings"""
        choice, both_joined_gap = st.skip_segments(), 5
        wanted = {0: ('intro',), 1: ('recap',)}.get(choice, ('recap', 'intro'))
        found = [(i.capitalize(), *self.segments[i]) for i in wanted if self.segments.get(i)]
        found = sorted([i for i in found if i[2] < self.total_time], key=lambda i: i[1])
        # there is often a scene between them, so only skip both at once when one follows the other
        if choice == 3 and len(found) == 2 and found[1][1] - found[0][2] <= both_joined_gap:
            return [('Recap & Intro', found[0][1], max(found[0][2], found[1][2]))]
        return found

    def check_skip(self):
        if not self.segments_ready or self.skip_button_open: return
        if self.skip_pending is None: self.skip_pending = self.segments_to_skip()
        if not self.skip_pending: return
        curr_time = self.getTime()
        segment = next((i for i in self.skip_pending if i[1] <= curr_time < i[2] - 3), None)
        if not segment: return
        # once each per playback, so going back to watch one is possible
        self.skip_pending.remove(segment)
        label, start, end = segment
        if self.skip_intro == 2:
            self.seekTime(end)
            ku.notification('Skipped %s' % label, 2000)
        else:
            self.skip_button_open = True
            Thread(target=self.show_skip_button, args=(label, end)).start()

    def show_skip_button(self, label, end):
        try:
            from windows.base_window import open_window
            pressed = open_window(('windows.skip_intro', 'SkipIntro'), 'skip_intro.xml', label=label, end_time=end)
            if pressed is True and self._owns_playback_session() and self.isPlayingVideo(): self.seekTime(end)
        except: pass
        finally: self.skip_button_open = False

    def credits_start(self):
        # a different cut of the episode can make these wrong, so only believe credits near the end
        credits_start = self.segments.get('credits')
        if credits_start and self.total_time * 0.7 <= credits_start <= self.total_time - 10: return credits_start
        return None

    def final_chapter(self):
        try:
            final_chapter = float(ku.get_infolabel('Player.Chapters').split(',')[-1])
            if final_chapter >= 90: return final_chapter
        except: pass
        return None

    def kill_dialog(self):
        try: self.sources_object._kill_progress_dialog()
        except: ku.close_all_dialog()

    def set_constants(self, url, obj):
        self.url = url
        self.sources_object = obj
        ku.set_property('fenlight.playback_session_id', self.playback_session_id)
        self.is_generic = self.sources_object == 'video'
        if not self.is_generic:
            queue_id = self.sources_object.params.get('queue_id')
            if queue_id:
                from modules.playback_queue import mark_started
                mark_started(queue_id)
            self.meta = self.sources_object.meta
            self.meta_get, self.kodi_monitor, self.playback_percent = self.meta.get, ku.kodi_monitor(), self.sources_object.playback_percent or 0.0
            self.playing_filename = self.sources_object.playing_filename
            self.media_marked, self.nextep_info_gathered, self.nextep_started = False, False, False
            self.segments, self.segments_ready, self.skip_intro, self.skip_pending, self.skip_button_open = {}, True, 0, None, False
            self.current_point = 0.0
            self.playback_successful, self.cancel_all_playback = None, False
            self.playing_item = self.sources_object.playing_item

    def set_playback_properties(self):
        try:
            if self.playing_filename: ku.set_property('subs.player_filename', self.playing_filename)
        except: pass

    def _owns_playback_session(self):
        return ku.get_property('fenlight.playback_session_id') == self.playback_session_id

    def clear_playback_properties(self, force=False):
        if not force and not self._owns_playback_session(): return
        ku.clear_property('fenlight.window_stack')
        ku.clear_property('subs.player_filename')
        ku.clear_property('fenlight.playback_session_id')

    def clear_playing_item(self):
        if self.playing_item['cache_provider'] == 'Offcloud':
            if self.playing_item.get('direct_debrid_link', False): return
            if st.store_resolved_to_cloud('Offcloud', 'package' in self.playing_item): return
            from apis.offcloud_api import Offcloud
            Offcloud.clear_played_torrent(self.playing_item)

    def run_error(self):
        try: self.sources_object.playback_successful = False
        except: pass
        self.clear_playback_properties()
        ku.notification('Playback Failed', 3500)
        return False