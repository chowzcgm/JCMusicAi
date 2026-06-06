import os
import numpy as np
from scipy.signal import butter, sosfilt
from pydub import AudioSegment
import tempfile

class AudioProcessor:
    @staticmethod
    def load_audio(file_path):
        """Loads audio file and returns normalized float32 samples, sample rate, and pydub properties."""
        audio = AudioSegment.from_file(file_path)
        sample_width = audio.sample_width
        frame_rate = audio.frame_rate
        channels = audio.channels
        
        # Convert pydub segment to numpy array
        samples = np.array(audio.get_array_of_samples())
        
        if channels == 2:
            samples = samples.reshape((-1, 2))
            
        # Normalize to float32 [-1.0, 1.0]
        if sample_width == 2:
            norm_factor = 32768.0
            dtype = np.int16
        elif sample_width == 1:
            norm_factor = 128.0
            dtype = np.int8
        elif sample_width == 4:
            norm_factor = 2147483648.0
            dtype = np.int32
        else:
            norm_factor = 32768.0
            dtype = np.int16
            
        samples_float = samples.astype(np.float32) / norm_factor
        return samples_float, frame_rate, sample_width, channels, dtype

    @staticmethod
    def save_audio(samples_float, frame_rate, sample_width, channels, dtype, out_path, format="wav", mp3_bitrate="192k"):
        """Converts float32 samples back to integers and saves the audio using pydub, stripping metadata."""
        # Clip to prevent overflow
        clipped = np.clip(samples_float, -1.0, 1.0)
        
        if sample_width == 2:
            scaled = (clipped * 32767.0).astype(np.int16)
        elif sample_width == 1:
            scaled = (clipped * 127.0).astype(np.int8)
        elif sample_width == 4:
            scaled = (clipped * 2147483647.0).astype(np.int32)
        else:
            scaled = (clipped * 32767.0).astype(np.int16)
            
        raw_bytes = scaled.tobytes()
        
        # Reconstruct audio segment
        audio_segment = AudioSegment(
            data=raw_bytes,
            sample_width=sample_width,
            frame_rate=frame_rate,
            channels=channels
        )
        
        # Export file - do NOT pass tags parameter to strip all metadata
        if format.lower() == "mp3":
            audio_segment.export(out_path, format="mp3", bitrate=mp3_bitrate)
        else:
            audio_segment.export(out_path, format="wav")

    @staticmethod
    def generate_random_walk_lfo(num_samples, fs, cutoff_hz=0.05):
        """Generates a smooth, non-periodic LFO by upsampling low-rate random noise.
        
        Uses numpy linear interpolation and a moving average filter to ensure
        numerical stability and perfectly smooth transitions (preventing clicks/crackles).
        """
        # Number of samples between random control points
        points_spacing = max(100, int(fs / cutoff_hz))
        num_points = int(np.ceil(num_samples / points_spacing)) + 2
        
        # Generate random points in [-1.0, 1.0]
        points = np.random.uniform(-1.0, 1.0, num_points).astype(np.float32)
        
        # Linear interpolation
        xp = np.arange(num_points) * points_spacing
        x = np.arange(num_samples)
        smooth_lfo = np.interp(x, xp, points).astype(np.float32)
        
        # Smooth out the linear corners using a moving average window
        window_size = max(5, int(points_spacing / 4))
        # Cap window size to 1023 to avoid O(N*M) slow convolution for low LFO rates
        window_size = min(window_size, 1023)
        # Ensure window size is not larger than num_samples // 2
        window_size = min(window_size, max(5, num_samples // 2))
        if window_size % 2 == 0:
            window_size += 1
            
        window = np.ones(window_size, dtype=np.float32) / window_size
        smooth_lfo = np.convolve(smooth_lfo, window, mode='same')
        
        # Normalize to exactly [-1.0, 1.0]
        max_val = np.max(np.abs(smooth_lfo))
        if max_val > 0.0:
            smooth_lfo /= max_val
            
        return smooth_lfo

    @staticmethod
    def apply_butterworth_filter(samples, cutoff, fs, btype, order=5):
        """Applies a Butterworth lowpass or highpass filter to the audio."""
        nyq = 0.5 * fs
        normal_cutoff = cutoff / nyq
        sos = butter(order, normal_cutoff, btype=btype, output='sos')
        
        if len(samples.shape) == 2:
            out_samples = np.zeros_like(samples)
            out_samples[:, 0] = sosfilt(sos, samples[:, 0])
            out_samples[:, 1] = sosfilt(sos, samples[:, 1])
            return out_samples
        else:
            return sosfilt(sos, samples)

    @staticmethod
    def apply_wow_flutter(samples, fs, rate=1.0, depth=0.00003):
        """Applies smooth random-walk timing/pitch modulation using a noise LFO.
        
        Uses independent LFOs for Left and Right channels to disrupt phase coherence.
        Depth is kept extremely low (e.g. 0.03ms) to avoid audible pitch defects.
        """
        if depth <= 0.0:
            return samples
            
        num_samples = len(samples)
        is_stereo = (len(samples.shape) == 2)
        out_samples = np.zeros_like(samples)
        
        if is_stereo:
            lfo_l = AudioProcessor.generate_random_walk_lfo(num_samples, fs, cutoff_hz=rate)
            lfo_r = AudioProcessor.generate_random_walk_lfo(num_samples, fs, cutoff_hz=rate * 1.1)
            
            delay_samples_l = depth * (0.5 * (1.0 + lfo_l)) * fs
            delay_samples_r = depth * (0.5 * (1.0 + lfo_r)) * fs
            
            for ch in range(2):
                ch_data = samples[:, ch]
                delay_samples = delay_samples_l if ch == 0 else delay_samples_r
                
                indices = np.arange(num_samples) - delay_samples
                indices = np.clip(indices, 0, num_samples - 1)
                
                idx_floor = np.floor(indices).astype(np.int32)
                idx_ceil = np.minimum(idx_floor + 1, num_samples - 1)
                frac = indices - idx_floor
                
                out_samples[:, ch] = (1.0 - frac) * ch_data[idx_floor] + frac * ch_data[idx_ceil]
        else:
            lfo = AudioProcessor.generate_random_walk_lfo(num_samples, fs, cutoff_hz=rate)
            delay_samples = depth * (0.5 * (1.0 + lfo)) * fs
            
            indices = np.arange(num_samples) - delay_samples
            indices = np.clip(indices, 0, num_samples - 1)
            
            idx_floor = np.floor(indices).astype(np.int32)
            idx_ceil = np.minimum(idx_floor + 1, num_samples - 1)
            frac = indices - idx_floor
            
            out_samples = (1.0 - frac) * samples[idx_floor] + frac * samples[idx_ceil]
            
        return out_samples

    @staticmethod
    def apply_temporal_drift(samples, fs, rate=0.045, max_drift_ms=16.0):
        """Applies a very slow, organic random-walk tempo and time drift to break AI grids."""
        if max_drift_ms <= 0.0:
            return samples
            
        num_samples = len(samples)
        is_stereo = (len(samples.shape) == 2)
        
        # We decompose drift into 80% common (breaks grid) and 20% independent L/R (breaks phase coherence)
        common_weight = 0.8
        indep_weight = 0.2
        
        depth_seconds = max_drift_ms / 1000.0
        common_lfo = AudioProcessor.generate_random_walk_lfo(num_samples, fs, cutoff_hz=rate)
        
        out_samples = np.zeros_like(samples)
        
        if is_stereo:
            lfo_l = AudioProcessor.generate_random_walk_lfo(num_samples, fs, cutoff_hz=rate * 1.2)
            lfo_r = AudioProcessor.generate_random_walk_lfo(num_samples, fs, cutoff_hz=rate * 1.2)
            
            delay_seconds_l = depth_seconds * (common_weight * (0.5 * (1.0 + common_lfo)) + indep_weight * (0.5 * (1.0 + lfo_l)))
            delay_samples_l = delay_seconds_l * fs
            
            delay_seconds_r = depth_seconds * (common_weight * (0.5 * (1.0 + common_lfo)) + indep_weight * (0.5 * (1.0 + lfo_r)))
            delay_samples_r = delay_seconds_r * fs
            
            for ch in range(2):
                ch_data = samples[:, ch]
                delay_samples = delay_samples_l if ch == 0 else delay_samples_r
                
                indices = np.arange(num_samples) - delay_samples
                indices = np.clip(indices, 0, num_samples - 1)
                
                idx_floor = np.floor(indices).astype(np.int32)
                idx_ceil = np.minimum(idx_floor + 1, num_samples - 1)
                frac = indices - idx_floor
                
                out_samples[:, ch] = (1.0 - frac) * ch_data[idx_floor] + frac * ch_data[idx_ceil]
        else:
            delay_seconds = depth_seconds * (0.5 * (1.0 + common_lfo))
            delay_samples = delay_seconds * fs
            
            indices = np.arange(num_samples) - delay_samples
            indices = np.clip(indices, 0, num_samples - 1)
            
            idx_floor = np.floor(indices).astype(np.int32)
            idx_ceil = np.minimum(idx_floor + 1, num_samples - 1)
            frac = indices - idx_floor
            
            out_samples = (1.0 - frac) * samples[idx_floor] + frac * samples[idx_ceil]
            
        return out_samples

    @staticmethod
    def apply_gain_humanizer(samples, fs, intensity=0.5):
        """Applies subtle random volume fluctuations to simulate natural human dynamic expression.
        
        This breaks the flat RMS and dynamic uniformity characteristic of AI models.
        """
        if intensity <= 0.0:
            return samples
            
        num_samples = len(samples)
        # Generate a slow LFO for volume modulation (e.g. 0.03Hz)
        lfo = AudioProcessor.generate_random_walk_lfo(num_samples, fs, cutoff_hz=0.03)
        
        # Scale LFO to +/- 0.8dB (amplitude factor 0.91 to 1.10)
        gain_db = lfo * (0.8 * intensity)
        gain_factor = 10 ** (gain_db / 20.0)
        
        if len(samples.shape) == 2:
            gain_factor = gain_factor[:, np.newaxis]
            
        return samples * gain_factor

    @staticmethod
    def apply_multiband_gain_humanizer(samples, fs, intensity=0.5):
        """Applies independent slow volume fluctuations to Low, Mid, and High frequency bands.
        
        This continuously disrupts the static spectral flatness, spectral shape, and MFCC
        statistics that AI detectors look for, without degrading audio quality.
        Uses a subtractive crossover for zero phase/coloration distortion.
        """
        if intensity <= 0.0:
            return samples
            
        num_samples = len(samples)
        nyq = 0.5 * fs
        is_stereo = (len(samples.shape) == 2)
        
        # 1. Design crossover filters
        # Low band: below 150 Hz
        # High band: above 4000 Hz
        sos_low = butter(2, 150.0 / nyq, btype='low', output='sos')
        sos_high = butter(2, 4000.0 / nyq, btype='high', output='sos')
        
        if is_stereo:
            low = np.stack([sosfilt(sos_low, samples[:, 0]), sosfilt(sos_low, samples[:, 1])], axis=1)
            high = np.stack([sosfilt(sos_high, samples[:, 0]), sosfilt(sos_high, samples[:, 1])], axis=1)
        else:
            low = sosfilt(sos_low, samples)
            high = sosfilt(sos_high, samples)
            
        # Subtractive crossover for mid frequencies
        mid = samples - low - high
        
        # Generate 3 independent slow random-walk LFOs (different speeds)
        lfo_low = AudioProcessor.generate_random_walk_lfo(num_samples, fs, cutoff_hz=0.035)
        lfo_mid = AudioProcessor.generate_random_walk_lfo(num_samples, fs, cutoff_hz=0.045)
        lfo_high = AudioProcessor.generate_random_walk_lfo(num_samples, fs, cutoff_hz=0.055)
        
        # Scale LFOs to +/- 1.0 dB * intensity
        gain_db_low = lfo_low * (1.0 * intensity)
        gain_db_mid = lfo_mid * (0.8 * intensity)
        gain_db_high = lfo_high * (1.2 * intensity)
        
        gain_low = 10 ** (gain_db_low / 20.0)
        gain_mid = 10 ** (gain_db_mid / 20.0)
        gain_high = 10 ** (gain_db_high / 20.0)
        
        if is_stereo:
            gain_low = gain_low[:, np.newaxis]
            gain_mid = gain_mid[:, np.newaxis]
            gain_high = gain_high[:, np.newaxis]
            
        # Mix modulated bands back
        out = low * gain_low + mid * gain_mid + high * gain_high
        
        # Normalize to prevent clipping
        max_val = np.max(np.abs(out))
        if max_val > 1.0:
            out /= max_val
            
        return out

    @staticmethod
    def apply_phase_scramble(samples, fs, intensity=0.5):
        """Disrupts phase coherence using a shallow flanger/chorus effect with phase inversion."""
        if intensity <= 0.0:
            return samples
            
        # Slow variable delay voice using random-walk
        rate = 0.15 + 0.25 * intensity
        depth = 0.0004 * intensity  # up to 0.4ms delay modulation
        modulated = AudioProcessor.apply_wow_flutter(samples, fs, rate=rate, depth=depth)
        
        # Mix: 85% original + 15% phase-modulated out-of-phase voice
        mixed = 0.85 * samples - 0.15 * modulated
        
        # Standardize peak level
        max_val = np.max(np.abs(mixed))
        if max_val > 1.0:
            mixed /= max_val
            
        return mixed

    @staticmethod
    def apply_noise_mask(samples, intensity=0.002, noise_type='pink'):
        """Layers envelope-tracked pink/white noise to mask spectrogram neural patterns 
        without creating audible hiss in quiet parts (acts as an envelope-controlled noise gate).
        """
        if intensity <= 0.0:
            return samples
            
        white = np.random.normal(0, 1, samples.shape).astype(np.float32)
        
        if noise_type == 'pink':
            from scipy.signal import lfilter
            b = [1]
            a = [1, -0.96]
            if len(samples.shape) == 2:
                noise = np.zeros_like(samples)
                noise[:, 0] = lfilter(b, a, white[:, 0])
                noise[:, 1] = lfilter(b, a, white[:, 1])
            else:
                noise = lfilter(b, a, white)
            noise = noise / np.std(noise)
        else:
            noise = white
            
        # Calculate local amplitude envelope (envelope follower)
        abs_samples = np.abs(samples)
        
        # 1-pole low-pass filter to smooth the envelope
        from scipy.signal import lfilter
        b_env = [0.005]
        a_env = [1, -0.995]
        
        if len(samples.shape) == 2:
            env_ch0 = lfilter(b_env, a_env, abs_samples[:, 0])
            env_ch1 = lfilter(b_env, a_env, abs_samples[:, 1])
            env = np.stack([env_ch0, env_ch1], axis=1)
        else:
            env = lfilter(b_env, a_env, abs_samples)
            
        # Limit envelope to 1.0 to avoid noise spikes in clipping peaks
        env = np.clip(env, 0.0, 1.0)
            
        # Multiply noise by audio envelope
        return samples + noise * (env * intensity)

    @staticmethod
    def apply_saturation(samples, fs, drive=1.3):
        """Applies soft-clipping tube saturation to the low-mid frequencies only.
        
        This prevents high-frequency transient distortion (which causes harsh digital
        "electric sound" or clipping in cymbals/sibilants) while adding warm harmonic
        richness to vocals, bass, and instruments.
        """
        if drive <= 1.0:
            return samples
            
        nyq = 0.5 * fs
        # Cutoff at 4.0kHz: only saturate frequencies below this
        sos_low = butter(2, 4000.0 / nyq, btype='low', output='sos')
        
        is_stereo = (len(samples.shape) == 2)
        if is_stereo:
            low = np.stack([sosfilt(sos_low, samples[:, 0]), sosfilt(sos_low, samples[:, 1])], axis=1)
        else:
            low = sosfilt(sos_low, samples)
            
        high = samples - low # subtractive crossover ensures perfect reconstruction
        
        scale = np.tanh(drive)
        saturated_low = np.tanh(low * drive) / scale
        
        out = saturated_low + high
        
        # Normalize
        max_val = np.max(np.abs(out))
        if max_val > 1.0:
            out /= max_val
            
        return out

    @staticmethod
    def apply_stereo_widening(samples, width=1.25):
        """Widens the stereo image by boosting Mid-Side (M/S) side bands in mid-high frequencies."""
        if len(samples.shape) != 2 or width <= 1.0:
            return samples
            
        left = samples[:, 0]
        right = samples[:, 1]
        
        mid = (left + right) * 0.5
        side = (left - right) * 0.5
        
        # Highpass the side channel so low bass frequencies remain solid mono (under 150Hz)
        fs = 44100 # Assumed default for safety
        sos_side_hp = butter(2, 150.0 / 22050.0, btype='high', output='sos')
        side_hp = sosfilt(sos_side_hp, side)
        side_lp = side - side_hp
        
        # Widen only mid-high frequencies of side channel
        side_widened = side_lp + (side_hp * width)
        
        # Re-matrix to L/R
        out_samples = np.zeros_like(samples)
        out_samples[:, 0] = mid + side_widened
        out_samples[:, 1] = mid - side_widened
        
        # Normalize
        max_val = np.max(np.abs(out_samples))
        if max_val > 1.0:
            out_samples /= max_val
            
        return out_samples

    @staticmethod
    def apply_bass_boost(samples, fs, boost_db=3.0):
        """Boosts and saturates the bass frequencies (<120Hz) to add sub-bass weight and texture."""
        if boost_db <= 0.0:
            return samples
            
        nyq = 0.5 * fs
        sos_low = butter(2, 120.0 / nyq, btype='low', output='sos')
        
        is_stereo = (len(samples.shape) == 2)
        if is_stereo:
            bass_ch0 = sosfilt(sos_low, samples[:, 0])
            bass_ch1 = sosfilt(sos_low, samples[:, 1])
            bass = np.stack([bass_ch0, bass_ch1], axis=1)
        else:
            bass = sosfilt(sos_low, samples)
            
        # Saturate isolated bass to add rich odd/even harmonics
        saturated_bass = np.tanh(bass * 1.3)
        
        # Mix back boosted saturated bass
        boost_factor = 10 ** (boost_db / 20.0) - 1.0
        out = samples + saturated_bass * boost_factor
        
        # Normalize
        max_val = np.max(np.abs(out))
        if max_val > 1.0:
            out /= max_val
            
        return out

    @staticmethod
    def apply_high_exciter(samples, fs, boost_db=2.0):
        """Generates clean high-frequency harmonics from the clean mid-range (2.5kHz - 6kHz).
        
        Instead of saturating existing high frequencies (which amplifies and distorts AI artifacts,
        creating "电流音"), this takes the clean mid-high range, drives it to generate clean,
        warm, harmonic overtones, high-passes it at 12kHz, and mixes it back.
        
        This successfully populates the high spectrum up to 20-22kHz, completely masking 
        the Suno 16kHz brick-wall cutoff without adding harsh digital buzz.
        """
        if boost_db <= 0.0:
            return samples
            
        nyq = 0.5 * fs
        
        # 1. Isolate clean mid-range (2.5kHz - 6kHz)
        sos_mid = butter(2, [2500.0 / nyq, 6000.0 / nyq], btype='bandpass', output='sos')
        is_stereo = (len(samples.shape) == 2)
        
        if is_stereo:
            mid_ch0 = sosfilt(sos_mid, samples[:, 0])
            mid_ch1 = sosfilt(sos_mid, samples[:, 1])
            mid = np.stack([mid_ch0, mid_ch1], axis=1)
        else:
            mid = sosfilt(sos_mid, samples)
            
        # 2. Drive the mid-range to generate clean high harmonics
        excited = np.tanh(mid * 2.2)
        
        # 3. High-pass the excited signal at 12kHz to isolate ONLY the new harmonics
        sos_excited_hp = butter(2, 12000.0 / nyq, btype='high', output='sos')
        
        if is_stereo:
            harmonics_ch0 = sosfilt(sos_excited_hp, excited[:, 0])
            harmonics_ch1 = sosfilt(sos_excited_hp, excited[:, 1])
            harmonics = np.stack([harmonics_ch0, harmonics_ch1], axis=1)
        else:
            harmonics = sosfilt(sos_excited_hp, excited)
            
        # 4. Mix the clean high harmonics back into the original signal
        boost_factor = 10 ** (boost_db / 20.0) - 1.0
        out = samples + harmonics * (boost_factor * 0.7)
        
        # Normalize
        max_val = np.max(np.abs(out))
        if max_val > 1.0:
            out /= max_val
            
        return out

    def process(self, in_file, out_file, params):
        """Executes the complete audio processing pipeline based on parameters."""
        # 1. Apply Speed/Pitch Shift on AudioSegment level (High Quality Resampling, no artifacts)
        audio = AudioSegment.from_file(in_file)
        speed = float(params.get('speed_shift', 1.015)) # default +1.5% speedup
        
        if speed != 1.0:
            new_rate = int(audio.frame_rate * speed)
            audio = audio._spawn(audio.raw_data, overrides={"frame_rate": new_rate})
            audio = audio.set_frame_rate(44100)
            
        # Write to temp WAV to load into numpy
        temp_wav = tempfile.NamedTemporaryFile(suffix=".wav", delete=False)
        temp_wav_path = temp_wav.name
        temp_wav.close()
        
        try:
            audio.export(temp_wav_path, format="wav")
            samples, fs, sample_width, channels, dtype = self.load_audio(temp_wav_path)
        finally:
            if os.path.exists(temp_wav_path):
                os.remove(temp_wav_path)
        
        # 2. Temporal Grid De-alignment (Slow organic random-walk tempo/time drift)
        # Directly targets temporal analyzers that check for rigid mechanical grids
        if params.get('temporal_drift', True):
            intensity = float(params.get('drift_intensity', 0.5))
            # Scale drift up to 30ms LFO delay shifts
            samples = self.apply_temporal_drift(samples, fs, rate=0.045, max_drift_ms=30.0 * intensity)
            
        # 3. Dynamic Gain Humanizer (Subtle LFO volume fluctuations)
        # Breaks flat RMS profiles and perfect AI dynamic consistency
        if params.get('gain_humanizer', True):
            intensity = float(params.get('gain_intensity', 0.5))
            samples = self.apply_gain_humanizer(samples, fs, intensity=intensity)
            samples = self.apply_multiband_gain_humanizer(samples, fs, intensity=intensity)
        
        # 3. Watermark & Fingerprint Eraser (High-pass + Phase modulation)
        if params.get('watermark_eraser', True):
            intensity = params.get('eraser_intensity', 0.5)
            # High-pass filter at 30Hz to remove AI sub-bass anomalies
            samples = self.apply_butterworth_filter(samples, cutoff=30.0, fs=fs, btype='high', order=4)
            # CRITICAL: We DO NOT apply a low-pass at 16.5kHz. 
            # Doing so leaves a clean brick-wall cutoff signature which detectors flag as Suno (old).
            # Instead, we keep the original high frequency container and fill it with real music harmonics.
            
            # Phase modulation / Chorus scramble (using stable random-walk LFO)
            samples = self.apply_phase_scramble(samples, fs, intensity=intensity)
            # Micro timing wow-flutter random walk drift
            samples = self.apply_wow_flutter(samples, fs, rate=1.0, depth=0.000035 * intensity)

        # 4. Singer Humanizer / Tube Saturation
        if params.get('singer_humanizer', True):
            drive = params.get('saturation_drive', 1.3)
            samples = self.apply_saturation(samples, fs, drive=drive)

        # 5. Bass Booster
        if params.get('bass_booster', True):
            boost_db = params.get('bass_boost_db', 2.5)
            samples = self.apply_bass_boost(samples, fs, boost_db=boost_db)

        # 6. High-frequency Exciter / Enhancer
        # Fills in the missing frequency spectrum above 16kHz with generated clean harmonics,
        # completely hiding the Suno 16kHz brick-wall cutoff without amplifying noise.
        if params.get('high_exciter', True):
            exciter_db = params.get('high_exciter_db', 2.0)
            samples = self.apply_high_exciter(samples, fs, boost_db=exciter_db)

        # 7. Stereo Widening (Mastering step)
        if params.get('stereo_widener', True):
            width = params.get('stereo_width', 1.25)
            samples = self.apply_stereo_widening(samples, width=width)

        # 8. Envelope-Tracked Noise Masking (Spec-Flatness disruption)
        if params.get('noise_mask', True):
            noise_vol = params.get('noise_volume', 0.002)
            noise_type = params.get('noise_type', 'pink')
            samples = self.apply_noise_mask(samples, intensity=noise_vol, noise_type=noise_type)

        # 9. Final Limiter
        samples = np.clip(samples, -0.98, 0.98)

        # 10. Save Audio & Metadata Strip
        # Double transcoding to completely destroy phase-locked watermarking patterns
        if params.get('transcode_mp3', True):
            temp_mp3 = tempfile.NamedTemporaryFile(suffix=".mp3", delete=False)
            temp_mp3_path = temp_mp3.name
            temp_mp3.close()
            
            try:
                bitrate = params.get('mp3_bitrate', '192k')
                self.save_audio(samples, fs, sample_width, channels, dtype, temp_mp3_path, format="mp3", mp3_bitrate=bitrate)
                samples, fs, sample_width, channels, dtype = self.load_audio(temp_mp3_path)
            finally:
                if os.path.exists(temp_mp3_path):
                    os.remove(temp_mp3_path)
                    
        # Save to final path (strips metadata)
        out_format = params.get('out_format', 'mp3')
        final_bitrate = params.get('final_bitrate', '320k')
        self.save_audio(samples, fs, sample_width, channels, dtype, out_file, format=out_format, mp3_bitrate=final_bitrate)
        
        return out_file
