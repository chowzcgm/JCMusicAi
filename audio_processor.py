import os
import numpy as np
import scipy.signal as signal
from scipy.signal import butter, sosfilt, lfilter, fftconvolve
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
            audio_segment.export(out_path, format="mp3", bitrate=mp3_bitrate, parameters=["-cutoff", "22000"])
        else:
            audio_segment.export(out_path, format="wav")

    @staticmethod
    def cubic_interpolate(samples, indices):
        """Vectorized cubic Catmull-Rom spline interpolation.
        
        Args:
            samples: 1D or 2D numpy array of audio samples.
            indices: 1D numpy array of target fractional indices.
        Returns:
            Interpolated audio samples.
        """
        num_samples = len(samples)
        is_stereo = (len(samples.shape) == 2)
        
        # Split into floor index and fractional part
        idx_1 = np.floor(indices).astype(np.int32)
        f = (indices - idx_1).astype(np.float32)
        
        # Calculate indices for the 4 surrounding points
        idx_0 = idx_1 - 1
        idx_2 = idx_1 + 1
        idx_3 = idx_1 + 2
        
        # Clip indices to stay within boundaries
        idx_0 = np.clip(idx_0, 0, num_samples - 1)
        idx_1 = np.clip(idx_1, 0, num_samples - 1)
        idx_2 = np.clip(idx_2, 0, num_samples - 1)
        idx_3 = np.clip(idx_3, 0, num_samples - 1)
        
        y0 = samples[idx_0]
        y1 = samples[idx_1]
        y2 = samples[idx_2]
        y3 = samples[idx_3]
        
        # Cubic spline Hermite coefficients (Catmull-Rom)
        a = -0.5 * y0 + 1.5 * y1 - 1.5 * y2 + 0.5 * y3
        b = y0 - 2.5 * y1 + 2.0 * y2 - 0.5 * y3
        c = -0.5 * y0 + 0.5 * y2
        d = y1
        
        if is_stereo:
            # Reshape f for broadcasting
            f_col = f[:, np.newaxis]
            out = a * (f_col ** 3) + b * (f_col ** 2) + c * f_col + d
        else:
            out = a * (f ** 3) + b * (f ** 2) + c * f + d
            
        return out.astype(np.float32)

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
    def apply_wow_flutter(samples, fs, rate=1.0, depth=0.000035):
        """Applies smooth random-walk timing/pitch modulation using a noise LFO.
        
        Uses channel-identical LFOs to preserve phase coherence and stereo correlation.
        """
        if depth <= 0.0:
            return samples
            
        num_samples = len(samples)
        is_stereo = (len(samples.shape) == 2)
        out_samples = np.zeros_like(samples)
        
        # Sinusoidal micro-vibrato to simulate organic vocal pitch variations
        t_vibrato = np.arange(num_samples) / fs
        vibrato = 0.25 * np.sin(2 * np.pi * 5.5 * t_vibrato)
        
        lfo = AudioProcessor.generate_random_walk_lfo(num_samples, fs, cutoff_hz=rate)
        combined_lfo = 0.7 * lfo + 0.3 * vibrato
        delay_samples = depth * (0.5 * (1.0 + combined_lfo)) * fs
        
        if is_stereo:
            for ch in range(2):
                ch_data = samples[:, ch]
                indices = np.arange(num_samples) - delay_samples
                indices = np.clip(indices, 0, num_samples - 1)
                out_samples[:, ch] = AudioProcessor.cubic_interpolate(ch_data, indices)
        else:
            indices = np.arange(num_samples) - delay_samples
            indices = np.clip(indices, 0, num_samples - 1)
            out_samples = AudioProcessor.cubic_interpolate(samples, indices)
            
        return out_samples

    @staticmethod
    def apply_variable_speed(samples, fs, base_speed=1.015, drift_depth=0.012):
        """Resamples the audio with a slowly varying speed/pitch factor.
        This simulates a tape machine with wow/drift, breaking global BPM grid detection.
        It dynamically adjusts the output length to consume the entire input audio.
        """
        if base_speed == 1.0 and drift_depth <= 0.0:
            return samples
            
        num_samples = len(samples)
        is_stereo = (len(samples.shape) == 2)
        
        # Estimate maximum output samples needed
        min_speed = max(0.5, base_speed - drift_depth)
        est_max_output = int(np.ceil(num_samples / min_speed)) + 1000
        
        # Generate LFO of estimated length (faster local fluctuations)
        lfo = AudioProcessor.generate_random_walk_lfo(est_max_output, fs, cutoff_hz=0.08)
        
        # Speed profile
        speeds = base_speed + lfo * drift_depth
        
        # Cumulative sum of 1/speed to map output indices to input indices
        input_indices = np.cumsum(1.0 / speeds)
        
        # Find where we reach the end of the input audio
        end_idx = np.where(input_indices >= num_samples - 1)[0]
        if len(end_idx) > 0:
            out_len = end_idx[0] + 1
            input_indices = input_indices[:out_len]
        else:
            out_len = est_max_output
            
        # Ensure we don't go out of bounds
        input_indices = np.clip(input_indices, 0.0, num_samples - 1)
        
        out_samples = AudioProcessor.cubic_interpolate(samples, input_indices)
            
        return out_samples

    @staticmethod
    def apply_temporal_drift(samples, fs, rate=0.045, max_drift_ms=16.0):
        """Applies a combined slow tempo drift and micro-grid jitter channel-identically to preserve stereo correlation."""
        if max_drift_ms <= 0.0:
            return samples
            
        num_samples = len(samples)
        is_stereo = (len(samples.shape) == 2)
        
        slow_lfo = AudioProcessor.generate_random_walk_lfo(num_samples, fs, cutoff_hz=rate)
        jitter_lfo = AudioProcessor.generate_random_walk_lfo(num_samples, fs, cutoff_hz=0.6)
        combined_lfo = 0.65 * slow_lfo + 0.35 * jitter_lfo
        
        depth_seconds = max_drift_ms / 1000.0
        delay_samples = depth_seconds * (0.5 * (1.0 + combined_lfo)) * fs
        
        out_samples = np.zeros_like(samples)
        
        if is_stereo:
            for ch in range(2):
                ch_data = samples[:, ch]
                indices = np.arange(num_samples) - delay_samples
                indices = np.clip(indices, 0, num_samples - 1)
                out_samples[:, ch] = AudioProcessor.cubic_interpolate(ch_data, indices)
        else:
            indices = np.arange(num_samples) - delay_samples
            indices = np.clip(indices, 0, num_samples - 1)
            out_samples = AudioProcessor.cubic_interpolate(samples, indices)
            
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
    def apply_frequency_shifter(samples, fs, shift_l=1.8, shift_r=2.3):
        """Applies channel-independent frequency shifting using Hilbert transform to destroy phase-locked watermarks."""
        from scipy.signal import hilbert
        
        num_samples = len(samples)
        is_stereo = (len(samples.shape) == 2)
        t = np.arange(num_samples) / fs
        
        if is_stereo:
            out = np.zeros_like(samples)
            # Left channel shift
            cos_omega_l = np.cos(2 * np.pi * shift_l * t).astype(np.float32)
            sin_omega_l = np.sin(2 * np.pi * shift_l * t).astype(np.float32)
            analytic_l = hilbert(samples[:, 0])
            out[:, 0] = np.real(analytic_l) * cos_omega_l - np.imag(analytic_l) * sin_omega_l
            
            # Right channel shift
            cos_omega_r = np.cos(2 * np.pi * shift_r * t).astype(np.float32)
            sin_omega_r = np.sin(2 * np.pi * shift_r * t).astype(np.float32)
            analytic_r = hilbert(samples[:, 1])
            out[:, 1] = np.real(analytic_r) * cos_omega_r - np.imag(analytic_r) * sin_omega_r
            return out
        else:
            cos_omega = np.cos(2 * np.pi * shift_l * t).astype(np.float32)
            sin_omega = np.sin(2 * np.pi * shift_l * t).astype(np.float32)
            analytic = hilbert(samples)
            return np.real(analytic) * cos_omega - np.imag(analytic) * sin_omega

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
    def apply_dynamic_allpass_cascade(samples, fs, num_stages=4, intensity=0.5):
        """Applies a cascade of modulated all-pass filters to scramble phase relationships."""
        if intensity <= 0.0:
            return samples
            
        num_samples = len(samples)
        is_stereo = (len(samples.shape) == 2)
        
        # Process in blocks to modulate the coefficients smoothly
        block_size = 2048
        num_blocks = int(np.ceil(num_samples / block_size))
        
        out = samples.copy()
        
        # Generate LFOs for each stage (faster modulation for phase jitter)
        lfos = []
        for i in range(num_stages):
            lfo = AudioProcessor.generate_random_walk_lfo(num_blocks, fs=1.0, cutoff_hz=1.0 * intensity)
            # Scale LFO to valid 'a' coefficient range, e.g. [-0.6, 0.6]
            a_mod = lfo * (0.55 * intensity)
            lfos.append(a_mod)
            
        # Filter states for each stage and channel (1st order state = 1 float)
        states_y = np.zeros((num_stages, 2 if is_stereo else 1), dtype=np.float32)
        
        for b in range(num_blocks):
            start = b * block_size
            end = min(start + block_size, num_samples)
            if start >= end:
                break
                
            # Process each stage in cascade
            for stage in range(num_stages):
                a = lfos[stage][b]
                b_coeff = [a, 1.0]
                a_coeff = [1.0, a]
                
                if is_stereo:
                    for ch in range(2):
                        zi = states_y[stage, ch]
                        y, zf = lfilter(b_coeff, a_coeff, out[start:end, ch], zi=[zi])
                        out[start:end, ch] = y
                        states_y[stage, ch] = zf[0]
                else:
                    zi = states_y[stage, 0]
                    y, zf = lfilter(b_coeff, a_coeff, out[start:end], zi=[zi])
                    out[start:end] = y
                    states_y[stage, 0] = zf[0]
                    
        return out

    @staticmethod
    def get_peaking_eq_coeffs(fc, gain_db, Q, fs):
        """Generates coefficients for a biquad peaking EQ filter."""
        a = 10 ** (gain_db / 40.0)
        w0 = 2 * np.pi * fc / fs
        alpha = np.sin(w0) / (2 * Q)
        
        b0 = 1 + alpha * a
        b1 = -2 * np.cos(w0)
        b2 = 1 - alpha * a
        a0 = 1 + alpha / a
        a1 = -2 * np.cos(w0)
        a2 = 1 - alpha / a
        
        return [b0/a0, b1/a0, b2/a0], [1.0, a1/a0, a2/a0]

    @staticmethod
    def apply_subtle_spectral_warp(samples, fs, intensity=0.5):
        """Applies a cascade of 5 independently sweeping peaking EQs with a narrower Q (1.5)
        and slightly higher gain (max ±2.2dB) channel-identically to warp Mel-Spectrogram features
        more aggressively, breaking vocoder harmonic alignment.
        """
        if intensity <= 0.0:
            return samples
            
        num_samples = len(samples)
        is_stereo = (len(samples.shape) == 2)
        block_size = 4096
        num_blocks = int(np.ceil(num_samples / block_size))
        out = samples.copy()
        
        # Q = 1.5 (narrower for harmonic disruption), max_gain = 2.2dB
        bands = [
            (200.0, 500.0, 1.6, 1.5, 0.025, 0.031),   # Low-Mid
            (500.0, 1500.0, 1.8, 1.5, 0.035, 0.041),  # Mid 1
            (1500.0, 4000.0, 2.0, 1.5, 0.045, 0.051), # Mid 2
            (4000.0, 9000.0, 2.0, 1.5, 0.055, 0.061), # High-Mid
            (9000.0, 16000.0, 2.2, 1.5, 0.065, 0.071) # High
        ]
        
        # Generate LFOs once for both channels to preserve phase/frequency symmetry
        lfos_fc = []
        lfos_gain = []
        for min_fc, max_fc, max_g, Q, r_fc, r_g in bands:
            lfos_fc.append(AudioProcessor.generate_random_walk_lfo(num_blocks, fs=1.0, cutoff_hz=r_fc))
            lfos_gain.append(AudioProcessor.generate_random_walk_lfo(num_blocks, fs=1.0, cutoff_hz=r_g))
            
        states = np.zeros((len(bands), 2, 2 if is_stereo else 1), dtype=np.float32)
        
        for b in range(num_blocks):
            start = b * block_size
            end = min(start + block_size, num_samples)
            if start >= end:
                break
                
            for idx, (min_fc, max_fc, max_g, Q, r_fc, r_g) in enumerate(bands):
                fc = min_fc + (lfos_fc[idx][b] + 1.0) * 0.5 * (max_fc - min_fc)
                gain = lfos_gain[idx][b] * (max_g * intensity)
                b_c, a_c = AudioProcessor.get_peaking_eq_coeffs(fc, gain, Q, fs)
                
                if is_stereo:
                    for ch in range(2):
                        zi = states[idx, :, ch]
                        y, zf = lfilter(b_c, a_c, out[start:end, ch], zi=zi)
                        out[start:end, ch] = y
                        states[idx, :, ch] = zf
                else:
                    zi = states[idx, :, 0]
                    y, zf = lfilter(b_c, a_c, out[start:end], zi=zi)
                    out[start:end] = y
                    states[idx, :, 0] = zf
                    
        return out

    @staticmethod
    def generate_vinyl_crackle(num_samples, fs, density=0.00004):
        """Generates organic vinyl record crackles (dust pops)."""
        pops = np.random.uniform(0, 1, num_samples) < density
        crackle = np.zeros(num_samples, dtype=np.float32)
        
        indices = np.where(pops)[0]
        for idx in indices:
            amp = np.random.uniform(0.06, 0.16)
            click = np.array([1.0, -0.8, 0.4, -0.2, 0.08, 0.0])
            click_len = len(click)
            if idx + click_len <= num_samples:
                crackle[idx:idx+click_len] = amp * click
            else:
                crackle[idx:] = amp * click[:num_samples - idx]
                
        # Bandpass filter the crackles (500Hz - 6000Hz)
        nyq = 0.5 * fs
        sos = butter(2, [500.0 / nyq, 6000.0 / nyq], btype='bandpass', output='sos')
        return sosfilt(sos, crackle)

    @staticmethod
    def apply_noise_mask(samples, fs, intensity=0.002, noise_type='pink'):
        """Layers envelope-tracked noise (pink noise / vinyl crackle) to mask spectrogram neural patterns."""
        if intensity <= 0.0:
            return samples
            
        num_samples = len(samples)
        is_stereo = (len(samples.shape) == 2)
        
        # Generate base pink noise
        white = np.random.normal(0, 1, samples.shape).astype(np.float32)
        b = [1.0]
        a = [1.0, -0.96]
        
        if is_stereo:
            noise = np.zeros_like(samples)
            noise[:, 0] = lfilter(b, a, white[:, 0])
            noise[:, 1] = lfilter(b, a, white[:, 1])
        else:
            noise = lfilter(b, a, white)
            
        std_val = np.std(noise)
        if std_val > 0.0:
            noise = noise / std_val
            
        # Add vinyl crackle if requested
        if noise_type == 'vinyl':
            if is_stereo:
                crackle_l = AudioProcessor.generate_vinyl_crackle(num_samples, fs, density=0.000045)
                crackle_r = AudioProcessor.generate_vinyl_crackle(num_samples, fs, density=0.000045)
                noise = 0.65 * noise + 0.35 * np.stack([crackle_l, crackle_r], axis=1)
            else:
                crackle = AudioProcessor.generate_vinyl_crackle(num_samples, fs, density=0.000045)
                noise = 0.65 * noise + 0.35 * crackle
                
        # Calculate local amplitude envelope
        abs_samples = np.abs(samples)
        b_env = [0.005]
        a_env = [1.0, -0.995]
        
        if is_stereo:
            env_ch0 = lfilter(b_env, a_env, abs_samples[:, 0])
            env_ch1 = lfilter(b_env, a_env, abs_samples[:, 1])
            env = np.stack([env_ch0, env_ch1], axis=1)
        else:
            env = lfilter(b_env, a_env, abs_samples)
            
        env = np.clip(env, 0.0, 1.0)
            
        return samples + noise * (env * intensity)

    @staticmethod
    def apply_saturation(samples, fs, drive=1.3):
        """Applies envelope-tracked, asymmetrical tube saturation to the low-mid frequencies only."""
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
        
        # Calculate local amplitude envelope of the low-mid signal
        abs_low = np.abs(low)
        b_env = [0.005]
        a_env = [1.0, -0.995]
        if is_stereo:
            env_ch0 = lfilter(b_env, a_env, abs_low[:, 0])
            env_ch1 = lfilter(b_env, a_env, abs_low[:, 1])
            env = np.stack([env_ch0, env_ch1], axis=1)
        else:
            env = lfilter(b_env, a_env, abs_low)
        env = np.clip(env * 1.5, 0.0, 1.0) # Boost envelope sensitivity slightly
        
        # Asymmetrical tube saturation driven dynamically by the envelope
        if is_stereo:
            saturated_low = np.zeros_like(low)
            for ch in range(2):
                ch_data = low[:, ch]
                ch_env = env[:, ch]
                dyn_drive = 1.0 + (drive - 1.0) * ch_env
                pos_mask = ch_data > 0
                sat_pos = np.tanh(ch_data * dyn_drive) / (np.tanh(dyn_drive) + 1e-8)
                sat_neg = np.tanh(ch_data * dyn_drive * 0.85) / (np.tanh(dyn_drive * 0.85) + 1e-8)
                saturated_low[:, ch] = np.where(pos_mask, sat_pos, sat_neg)
        else:
            dyn_drive = 1.0 + (drive - 1.0) * env
            pos_mask = low > 0
            sat_pos = np.tanh(low * dyn_drive) / (np.tanh(dyn_drive) + 1e-8)
            sat_neg = np.tanh(low * dyn_drive * 0.85) / (np.tanh(dyn_drive * 0.85) + 1e-8)
            saturated_low = np.where(pos_mask, sat_pos, sat_neg)
            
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
        """Boosts and saturates the bass frequencies (<120Hz) to add sub-bass weight and texture,
        completely replacing the original watermarked bass to prevent detection.
        """
        if boost_db <= 0.0:
            return samples
            
        nyq = 0.5 * fs
        sos_low = butter(2, 120.0 / nyq, btype='low', output='sos')
        
        # Isolate bass using SciPy filtering along the time axis
        bass = sosfilt(sos_low, samples, axis=0)
            
        # Saturate isolated bass to add rich odd/even harmonics
        saturated_bass = np.tanh(bass * 1.3)
        
        # Mix back boosted saturated bass, replacing the original watermarked bass
        boost_factor = 10 ** (boost_db / 20.0)
        out = (samples - bass) + saturated_bass * boost_factor
        
        # Normalize
        max_val = np.max(np.abs(out))
        if max_val > 1.0:
            out /= max_val
            
        return out

    @staticmethod
    def apply_high_exciter(samples, fs, boost_db=2.0):
        """Generates clean high-frequency harmonics from the clean mid-range (2.5kHz - 6kHz)
        combined with subtle envelope-tracked pink noise to mask spectral fingerprints.
        """
        if boost_db <= 0.0:
            return samples
            
        nyq = 0.5 * fs
        
        # 1. Isolate clean mid-range (2.5kHz - 8kHz)
        sos_mid = butter(2, [2500.0 / nyq, 8000.0 / nyq], btype='bandpass', output='sos')
        is_stereo = (len(samples.shape) == 2)
        
        if is_stereo:
            mid_ch0 = sosfilt(sos_mid, samples[:, 0])
            mid_ch1 = sosfilt(sos_mid, samples[:, 1])
            mid = np.stack([mid_ch0, mid_ch1], axis=1)
        else:
            mid = sosfilt(sos_mid, samples)
            
        # 2. Normalize mid-range per channel before applying non-linearity
        mid_norm = np.zeros_like(mid)
        if is_stereo:
            for ch in range(2):
                peak = np.max(np.abs(mid[:, ch])) + 1e-8
                mid_norm[:, ch] = mid[:, ch] / peak
        else:
            peak = np.max(np.abs(mid)) + 1e-8
            mid_norm = mid / peak
            
        # 3. Rectification generates rich high-order harmonics
        excited = np.abs(mid_norm)
        
        # 4. High-pass the excited signal at 12kHz to isolate ONLY the new harmonics
        sos_excited_hp = butter(2, 12000.0 / nyq, btype='high', output='sos')
        
        if is_stereo:
            harmonics_ch0 = sosfilt(sos_excited_hp, excited[:, 0])
            harmonics_ch1 = sosfilt(sos_excited_hp, excited[:, 1])
            harmonics = np.stack([harmonics_ch0, harmonics_ch1], axis=1)
        else:
            harmonics = sosfilt(sos_excited_hp, excited)
            
        # 5. Lowpass the original signal at 15kHz to wipe out high-frequency watermarks
        sos_lp = butter(4, 15000.0 / nyq, btype='low', output='sos')
        clean_samples = sosfilt(sos_lp, samples, axis=0)
        
        # 6. Generate shaped pink noise (above 15kHz) for air/stochastic masking
        white = np.random.normal(0, 1, samples.shape).astype(np.float32)
        b_pink = [1.0]
        a_pink = [1.0, -0.96]
        if is_stereo:
            pnoise = np.zeros_like(samples)
            pnoise[:, 0] = lfilter(b_pink, a_pink, white[:, 0])
            pnoise[:, 1] = lfilter(b_pink, a_pink, white[:, 1])
        else:
            pnoise = lfilter(b_pink, a_pink, white)
        std_val = np.std(pnoise)
        if std_val > 0.0:
            pnoise = pnoise / std_val
            
        sos_noise = butter(2, [15000.0 / nyq, 21900.0 / nyq], btype='bandpass', output='sos')
        if is_stereo:
            hnoise = np.stack([sosfilt(sos_noise, pnoise[:, 0]), sosfilt(sos_noise, pnoise[:, 1])], axis=1)
        else:
            hnoise = sosfilt(sos_noise, pnoise)
            
        # Envelope tracking of original signal's amplitude
        abs_samples = np.abs(samples)
        b_env = [0.002]
        a_env = [1.0, -0.998]
        if is_stereo:
            env = np.stack([lfilter(b_env, a_env, abs_samples[:, 0]), lfilter(b_env, a_env, abs_samples[:, 1])], axis=1)
        else:
            env = lfilter(b_env, a_env, abs_samples)
        env = np.clip(env, 0.0, 1.0)
        
        # 7. Mix clean high harmonics and stochastic pink noise air back
        mix_level = 0.035 * boost_db
        noise_level = 0.0025 * boost_db
        out = clean_samples + harmonics * mix_level + hnoise * env * noise_level
        
        # Normalize
        max_val = np.max(np.abs(out))
        if max_val > 1.0:
            out /= max_val
            
        return out

    @staticmethod
    def apply_room_reverb(samples, fs, room_size=0.035, decay=9.0, wet=0.04):
        """Applies subtle room convolution reverb ONLY to the mid-range (300Hz - 4kHz).
        
        This focuses the reflections on the vocals and instruments (blurring AI vocoder blocks)
        while leaving kick/bass/cymbals dry and transients crisp (preserving Spectral Variance).
        """
        if wet <= 0.0:
            return samples
            
        num_samples = len(samples)
        is_stereo = (len(samples.shape) == 2)
        
        # 1. Bandpass filter original signal to isolate mid-range (300Hz - 4000Hz)
        nyq = 0.5 * fs
        sos_bp = butter(2, [300.0 / nyq, 4000.0 / nyq], btype='bandpass', output='sos')
        if is_stereo:
            mid = np.stack([sosfilt(sos_bp, samples[:, 0]), sosfilt(sos_bp, samples[:, 1])], axis=1)
        else:
            mid = sosfilt(sos_bp, samples)
            
        # 2. Generate synthetic IR
        ir_len = int(room_size * fs)
        t_ir = np.arange(ir_len) / fs
        
        ir_l = np.random.normal(0, 1, ir_len).astype(np.float32) * np.exp(-decay * t_ir)
        ir_r = np.random.normal(0, 1, ir_len).astype(np.float32) * np.exp(-decay * t_ir)
        
        # Bandpass the IR to match the acoustic target (150Hz to 6000Hz)
        sos_ir = butter(2, [150.0 / nyq, 6000.0 / nyq], btype='bandpass', output='sos')
        ir_l = sosfilt(sos_ir, ir_l)
        ir_r = sosfilt(sos_ir, ir_r)
        
        # Normalize IR
        ir_l = ir_l / (np.max(np.abs(ir_l)) + 1e-8)
        ir_r = ir_r / (np.max(np.abs(ir_r)) + 1e-8)
        
        # 3. Convolve ONLY the isolated mid-range
        if is_stereo:
            rev_l = fftconvolve(mid[:, 0], ir_l, mode='full')[:num_samples]
            rev_r = fftconvolve(mid[:, 1], ir_r, mode='full')[:num_samples]
            
            # Mix convolved mid-range back into the original full-band audio
            out = samples.copy()
            out[:, 0] = samples[:, 0] + wet * (rev_l - mid[:, 0])
            out[:, 1] = samples[:, 1] + wet * (rev_r - mid[:, 1])
        else:
            rev = fftconvolve(mid, ir_l, mode='full')[:num_samples]
            out = samples + wet * (rev - mid)
            
        # Normalize to prevent clipping
        max_val = np.max(np.abs(out))
        if max_val > 1.0:
            out /= max_val
            
        return out

    @staticmethod
    def apply_tape_hiss(samples, fs, hiss_level=0.0003):
        """Adds a very low-level static analog noise floor high-passed at 200Hz to avoid low-end mud."""
        if hiss_level <= 0.0:
            return samples
            
        num_samples = len(samples)
        is_stereo = (len(samples.shape) == 2)
        shape = samples.shape
        
        white = np.random.normal(0, 1, shape).astype(np.float32)
        b = [1.0]
        a = [1.0, -0.95] # lowpass filter
        
        if is_stereo:
            noise = np.zeros_like(samples)
            noise[:, 0] = lfilter(b, a, white[:, 0])
            noise[:, 1] = lfilter(b, a, white[:, 1])
        else:
            noise = lfilter(b, a, white)
            
        std_val = np.std(noise)
        if std_val > 0.0:
            noise = noise / std_val
            
        # Bandpass filter the hiss (200Hz - 10000Hz) to keep kick/sub-bass dry
        nyq = 0.5 * fs
        sos_bp = butter(2, [200.0 / nyq, 10000.0 / nyq], btype='bandpass', output='sos')
        noise = sosfilt(sos_bp, noise, axis=0)
        
        out = samples + noise * hiss_level
        
        max_val = np.max(np.abs(out))
        if max_val > 1.0:
            out /= max_val
            
        return out

    @staticmethod
    def apply_transient_softener(samples, fs, intensity=0.5):
        """Softens sharp transients identically on L/R using dynamic envelope tracking.
        This disrupts the rigid beat grid of AI drums (fooling Temporal CNN) 
        without causing L/R phase cancellations.
        """
        if intensity <= 0.0:
            return samples
            
        num_samples = len(samples)
        is_stereo = (len(samples.shape) == 2)
        
        # Get absolute mono signal for envelope detection
        if is_stereo:
            mono_abs = np.mean(np.abs(samples), axis=1)
        else:
            mono_abs = np.abs(samples)
            
        # Design fast and slow envelope detectors
        # Fast envelope (2ms attack)
        alpha_fast = 1.0 / (0.002 * fs + 1.0)
        # Slow envelope (30ms release/integration)
        alpha_slow = 1.0 / (0.030 * fs + 1.0)
        
        # Apply filters to get envelopes
        env_fast = lfilter([alpha_fast], [1.0, -(1.0 - alpha_fast)], mono_abs)
        env_slow = lfilter([alpha_slow], [1.0, -(1.0 - alpha_slow)], mono_abs)
        
        # Calculate transient ratio
        ratio = env_fast / (env_slow + 1e-6)
        
        # Attenuate gain when ratio is high (sharp transient)
        # Threshold at 1.15, gain reduces proportionally to intensity
        gain = 1.0 - 0.28 * intensity * np.maximum(0.0, ratio - 1.15)
        # Cap gain reduction to keep it musical (max 6.5dB attenuation)
        gain = np.clip(gain, 0.55, 1.0)
        
        # Smooth the gain curve slightly to prevent clicks (5ms lowpass)
        alpha_smooth = 1.0 / (0.005 * fs + 1.0)
        gain = lfilter([alpha_smooth], [1.0, -(1.0 - alpha_smooth)], gain)
        
        # Apply identically to Left and Right channels
        if is_stereo:
            out = samples * gain[:, np.newaxis]
        else:
            out = samples * gain
            
        return out

    @staticmethod
    def apply_frequency_shifter_indep(samples, fs, shift_l=1.8, shift_r=2.3):
        """Applies channel-independent frequency shifting using Hilbert transform."""
        from scipy.signal import hilbert
        num_samples = len(samples)
        is_stereo = (len(samples.shape) == 2)
        t = np.arange(num_samples) / fs
        
        if is_stereo:
            out = np.zeros_like(samples)
            cos_omega_l = np.cos(2 * np.pi * shift_l * t).astype(np.float32)
            sin_omega_l = np.sin(2 * np.pi * shift_l * t).astype(np.float32)
            analytic_l = hilbert(samples[:, 0])
            out[:, 0] = np.real(analytic_l) * cos_omega_l - np.imag(analytic_l) * sin_omega_l
            
            cos_omega_r = np.cos(2 * np.pi * shift_r * t).astype(np.float32)
            sin_omega_r = np.sin(2 * np.pi * shift_r * t).astype(np.float32)
            analytic_r = hilbert(samples[:, 1])
            out[:, 1] = np.real(analytic_r) * cos_omega_r - np.imag(analytic_r) * sin_omega_r
            return out
        else:
            cos_omega = np.cos(2 * np.pi * shift_l * t).astype(np.float32)
            sin_omega = np.sin(2 * np.pi * shift_l * t).astype(np.float32)
            analytic = hilbert(samples)
            return np.real(analytic) * cos_omega - np.imag(analytic) * sin_omega

    @staticmethod
    def apply_temporal_drift_indep(samples, fs, rate_l=0.045, rate_r=0.052, max_drift_ms=25.0):
        """Applies channel-independent temporal drift and jitter."""
        if max_drift_ms <= 0.0:
            return samples
            
        num_samples = len(samples)
        is_stereo = (len(samples.shape) == 2)
        out_samples = np.zeros_like(samples)
        depth_seconds = max_drift_ms / 1000.0
        
        if is_stereo:
            # Left channel
            lfo_slow_l = AudioProcessor.generate_random_walk_lfo(num_samples, fs, cutoff_hz=rate_l)
            lfo_jitter_l = AudioProcessor.generate_random_walk_lfo(num_samples, fs, cutoff_hz=0.6)
            lfo_l = 0.65 * lfo_slow_l + 0.35 * lfo_jitter_l
            delay_l = depth_seconds * (0.5 * (1.0 + lfo_l)) * fs
            indices_l = np.arange(num_samples) - delay_l
            indices_l = np.clip(indices_l, 0, num_samples - 1)
            out_samples[:, 0] = AudioProcessor.cubic_interpolate(samples[:, 0], indices_l)
            
            # Right channel
            lfo_slow_r = AudioProcessor.generate_random_walk_lfo(num_samples, fs, cutoff_hz=rate_r)
            lfo_jitter_r = AudioProcessor.generate_random_walk_lfo(num_samples, fs, cutoff_hz=0.65)
            lfo_r = 0.65 * lfo_slow_r + 0.35 * lfo_jitter_r
            delay_r = depth_seconds * (0.5 * (1.0 + lfo_r)) * fs
            indices_r = np.arange(num_samples) - delay_r
            indices_r = np.clip(indices_r, 0, num_samples - 1)
            out_samples[:, 1] = AudioProcessor.cubic_interpolate(samples[:, 1], indices_r)
        else:
            lfo_slow = AudioProcessor.generate_random_walk_lfo(num_samples, fs, cutoff_hz=rate_l)
            lfo_jitter = AudioProcessor.generate_random_walk_lfo(num_samples, fs, cutoff_hz=0.6)
            lfo = 0.65 * lfo_slow + 0.35 * lfo_jitter
            delay = depth_seconds * (0.5 * (1.0 + lfo)) * fs
            indices = np.arange(num_samples) - delay
            indices = np.clip(indices, 0, num_samples - 1)
            out_samples = AudioProcessor.cubic_interpolate(samples, indices)
            
        return out_samples

    @staticmethod
    def apply_wow_flutter_indep(samples, fs, rate_l=1.0, rate_r=1.15, depth=0.00015):
        """Applies channel-independent wow and flutter timing/pitch modulation."""
        if depth <= 0.0:
            return samples
            
        num_samples = len(samples)
        is_stereo = (len(samples.shape) == 2)
        out_samples = np.zeros_like(samples)
        t_vibrato = np.arange(num_samples) / fs
        
        if is_stereo:
            # Left
            vibrato_l = 0.25 * np.sin(2 * np.pi * 5.5 * t_vibrato)
            lfo_l = AudioProcessor.generate_random_walk_lfo(num_samples, fs, cutoff_hz=rate_l)
            combined_lfo_l = 0.7 * lfo_l + 0.3 * vibrato_l
            delay_l = depth * (0.5 * (1.0 + combined_lfo_l)) * fs
            indices_l = np.arange(num_samples) - delay_l
            indices_l = np.clip(indices_l, 0, num_samples - 1)
            out_samples[:, 0] = AudioProcessor.cubic_interpolate(samples[:, 0], indices_l)
            
            # Right
            vibrato_r = 0.25 * np.sin(2 * np.pi * 5.7 * t_vibrato)
            lfo_r = AudioProcessor.generate_random_walk_lfo(num_samples, fs, cutoff_hz=rate_r)
            combined_lfo_r = 0.7 * lfo_r + 0.3 * vibrato_r
            delay_r = depth * (0.5 * (1.0 + combined_lfo_r)) * fs
            indices_r = np.arange(num_samples) - delay_r
            indices_r = np.clip(indices_r, 0, num_samples - 1)
            out_samples[:, 1] = AudioProcessor.cubic_interpolate(samples[:, 1], indices_r)
        else:
            vibrato = 0.25 * np.sin(2 * np.pi * 5.5 * t_vibrato)
            lfo = AudioProcessor.generate_random_walk_lfo(num_samples, fs, cutoff_hz=rate_l)
            combined_lfo = 0.7 * lfo + 0.3 * vibrato
            delay = depth * (0.5 * (1.0 + combined_lfo)) * fs
            indices = np.arange(num_samples) - delay
            indices = np.clip(indices, 0, num_samples - 1)
            out_samples = AudioProcessor.cubic_interpolate(samples, indices)
            
        return out_samples

    @staticmethod
    def apply_subtle_spectral_warp_indep(samples, fs, intensity=0.5):
        """Applies a cascade of sweeping peaking EQs independently to Left and Right channels."""
        if intensity <= 0.0:
            return samples
            
        num_samples = len(samples)
        is_stereo = (len(samples.shape) == 2)
        block_size = 4096
        num_blocks = int(np.ceil(num_samples / block_size))
        out = samples.copy()
        
        bands = [
            (200.0, 500.0, 1.6, 1.5, 0.025, 0.031),   # Low-Mid
            (500.0, 1500.0, 1.8, 1.5, 0.035, 0.041),  # Mid 1
            (1500.0, 4000.0, 2.0, 1.5, 0.045, 0.051), # Mid 2
            (4000.0, 9000.0, 2.0, 1.5, 0.055, 0.061), # High-Mid
            (9000.0, 16000.0, 2.2, 1.5, 0.065, 0.071) # High
        ]
        
        lfos_fc_l = []
        lfos_fc_r = []
        lfos_gain_l = []
        lfos_gain_r = []
        for min_fc, max_fc, max_g, Q, r_fc, r_g in bands:
            lfos_fc_l.append(AudioProcessor.generate_random_walk_lfo(num_blocks, fs=1.0, cutoff_hz=r_fc))
            lfos_fc_r.append(AudioProcessor.generate_random_walk_lfo(num_blocks, fs=1.0, cutoff_hz=r_fc * 1.15))
            lfos_gain_l.append(AudioProcessor.generate_random_walk_lfo(num_blocks, fs=1.0, cutoff_hz=r_g))
            lfos_gain_r.append(AudioProcessor.generate_random_walk_lfo(num_blocks, fs=1.0, cutoff_hz=r_g * 1.15))
            
        states = np.zeros((len(bands), 2, 2 if is_stereo else 1), dtype=np.float32)
        
        for b in range(num_blocks):
            start = b * block_size
            end = min(start + block_size, num_samples)
            if start >= end:
                break
                
            for idx, (min_fc, max_fc, max_g, Q, r_fc, r_g) in enumerate(bands):
                if is_stereo:
                    # Left
                    fc_l = min_fc + (lfos_fc_l[idx][b] + 1.0) * 0.5 * (max_fc - min_fc)
                    gain_l = lfos_gain_l[idx][b] * (max_g * intensity)
                    b_l, a_l = AudioProcessor.get_peaking_eq_coeffs(fc_l, gain_l, Q, fs)
                    zi_l = states[idx, :, 0]
                    y_l, zf_l = lfilter(b_l, a_l, out[start:end, 0], zi=zi_l)
                    out[start:end, 0] = y_l
                    states[idx, :, 0] = zf_l
                    
                    # Right
                    fc_r = min_fc + (lfos_fc_r[idx][b] + 1.0) * 0.5 * (max_fc - min_fc)
                    gain_r = lfos_gain_r[idx][b] * (max_g * intensity)
                    b_r, a_r = AudioProcessor.get_peaking_eq_coeffs(fc_r, gain_r, Q, fs)
                    zi_r = states[idx, :, 1]
                    y_r, zf_r = lfilter(b_r, a_r, out[start:end, 1], zi=zi_r)
                    out[start:end, 1] = y_r
                    states[idx, :, 1] = zf_r
                else:
                    fc = min_fc + (lfos_fc_l[idx][b] + 1.0) * 0.5 * (max_fc - min_fc)
                    gain = lfos_gain_l[idx][b] * (max_g * intensity)
                    b_c, a_c = AudioProcessor.get_peaking_eq_coeffs(fc, gain, Q, fs)
                    zi = states[idx, :, 0]
                    y, zf = lfilter(b_c, a_c, out[start:end], zi=zi)
                    out[start:end] = y
                    states[idx, :, 0] = zf
                    
        return out

    @staticmethod
    def apply_dynamic_allpass_cascade_indep(samples, fs, num_stages=8, intensity=0.5):
        """Applies a cascade of modulated all-pass filters with independent L/R modulations."""
        if intensity <= 0.0:
            return samples
            
        num_samples = len(samples)
        is_stereo = (len(samples.shape) == 2)
        
        block_size = 2048
        num_blocks = int(np.ceil(num_samples / block_size))
        
        out = samples.copy()
        
        # Generate independent LFOs for each stage and channel
        lfos_l = []
        lfos_r = []
        for i in range(num_stages):
            lfos_l.append(AudioProcessor.generate_random_walk_lfo(num_blocks, fs=1.0, cutoff_hz=1.0 * intensity))
            lfos_r.append(AudioProcessor.generate_random_walk_lfo(num_blocks, fs=1.0, cutoff_hz=1.15 * intensity))
            
        states_y = np.zeros((num_stages, 2 if is_stereo else 1), dtype=np.float32)
        
        for b in range(num_blocks):
            start = b * block_size
            end = min(start + block_size, num_samples)
            if start >= end:
                break
                
            for stage in range(num_stages):
                if is_stereo:
                    # Left
                    a_l = lfos_l[stage][b] * (0.55 * intensity)
                    b_l, a_coeff_l = [a_l, 1.0], [1.0, a_l]
                    zi_l = states_y[stage, 0]
                    y_l, zf_l = lfilter(b_l, a_coeff_l, out[start:end, 0], zi=[zi_l])
                    out[start:end, 0] = y_l
                    states_y[stage, 0] = zf_l[0]
                    
                    # Right
                    a_r = lfos_r[stage][b] * (0.55 * intensity)
                    b_r, a_coeff_r = [a_r, 1.0], [1.0, a_r]
                    zi_r = states_y[stage, 1]
                    y_r, zf_r = lfilter(b_r, a_coeff_r, out[start:end, 1], zi=[zi_r])
                    out[start:end, 1] = y_r
                    states_y[stage, 1] = zf_r[0]
                else:
                    a = lfos_l[stage][b] * (0.55 * intensity)
                    b_coeff, a_coeff = [a, 1.0], [1.0, a]
                    zi = states_y[stage, 0]
                    y, zf = lfilter(b_coeff, a_coeff, out[start:end], zi=[zi])
                    out[start:end] = y
                    states_y[stage, 0] = zf[0]
                    
        return out

    @staticmethod
    def apply_fast_vibrato_identical(samples, fs, rate=6.0, depth=0.00018):
        """Applies a fast, channel-identical pitch vibrato to smear spectral lines."""
        if depth <= 0.0:
            return samples
        num_samples = len(samples)
        is_stereo = (len(samples.shape) == 2)
        out_samples = np.zeros_like(samples)
        
        t = np.arange(num_samples) / fs
        lfo = np.sin(2 * np.pi * rate * t).astype(np.float32)
        noise_lfo = AudioProcessor.generate_random_walk_lfo(num_samples, fs, cutoff_hz=1.5)
        combined = 0.7 * lfo + 0.3 * noise_lfo
        delay_samples = depth * (0.5 * (1.0 + combined)) * fs
        
        if is_stereo:
            for ch in range(2):
                ch_data = samples[:, ch]
                indices = np.arange(num_samples) - delay_samples
                indices = np.clip(indices, 0, num_samples - 1)
                out_samples[:, ch] = AudioProcessor.cubic_interpolate(ch_data, indices)
        else:
            indices = np.arange(num_samples) - delay_samples
            indices = np.clip(indices, 0, num_samples - 1)
            out_samples = AudioProcessor.cubic_interpolate(samples, indices)
        return out_samples

    @staticmethod
    def apply_fast_temporal_jitter_identical(samples, fs, rate=2.5, max_drift_ms=10.0):
        """Applies a fast, channel-identical timing jitter to break local quantization grid."""
        if max_drift_ms <= 0.0:
            return samples
        num_samples = len(samples)
        is_stereo = (len(samples.shape) == 2)
        out_samples = np.zeros_like(samples)
        
        lfo = AudioProcessor.generate_random_walk_lfo(num_samples, fs, cutoff_hz=rate)
        t = np.arange(num_samples) / fs
        wobble = np.sin(2 * np.pi * 1.2 * t).astype(np.float32)
        combined = 0.8 * lfo + 0.2 * wobble
        delay_samples = (max_drift_ms / 1000.0) * (0.5 * (1.0 + combined)) * fs
        
        if is_stereo:
            for ch in range(2):
                ch_data = samples[:, ch]
                indices = np.arange(num_samples) - delay_samples
                indices = np.clip(indices, 0, num_samples - 1)
                out_samples[:, ch] = AudioProcessor.cubic_interpolate(ch_data, indices)
        else:
            indices = np.arange(num_samples) - delay_samples
            indices = np.clip(indices, 0, num_samples - 1)
            out_samples = AudioProcessor.cubic_interpolate(samples, indices)
        return out_samples

    @staticmethod
    def apply_fast_spectral_warp_identical(samples, fs, intensity=0.5):
        """Applies a cascade of sweeping peaking EQs channel-identically with fast rates (1.8Hz - 3.2Hz)."""
        if intensity <= 0.0:
            return samples
        num_samples = len(samples)
        is_stereo = (len(samples.shape) == 2)
        block_size = 2048
        num_blocks = int(np.ceil(num_samples / block_size))
        out = samples.copy()
        
        bands = [
            (200.0, 600.0, 1.8, 1.5, 1.8, 2.2),
            (600.0, 1800.0, 2.0, 1.5, 2.4, 2.8),
            (1800.0, 4000.0, 2.2, 1.5, 3.0, 3.5)
        ]
        
        lfos_fc = []
        lfos_gain = []
        for min_fc, max_fc, max_g, Q, r_fc, r_g in bands:
            lfos_fc.append(AudioProcessor.generate_random_walk_lfo(num_blocks, fs=1.0, cutoff_hz=r_fc))
            lfos_gain.append(AudioProcessor.generate_random_walk_lfo(num_blocks, fs=1.0, cutoff_hz=r_g))
            
        states = np.zeros((len(bands), 2, 2 if is_stereo else 1), dtype=np.float32)
        
        for b in range(num_blocks):
            start = b * block_size
            end = min(start + block_size, num_samples)
            if start >= end:
                break
                
            for idx, (min_fc, max_fc, max_g, Q, r_fc, r_g) in enumerate(bands):
                fc = min_fc + (lfos_fc[idx][b] + 1.0) * 0.5 * (max_fc - min_fc)
                gain = lfos_gain[idx][b] * (max_g * intensity)
                b_c, a_c = AudioProcessor.get_peaking_eq_coeffs(fc, gain, Q, fs)
                
                if is_stereo:
                    for ch in range(2):
                        zi = states[idx, :, ch]
                        y, zf = lfilter(b_c, a_c, out[start:end, ch], zi=zi)
                        out[start:end, ch] = y
                        states[idx, :, ch] = zf
                else:
                    zi = states[idx, :, 0]
                    y, zf = lfilter(b_c, a_c, out[start:end], zi=zi)
                    out[start:end] = y
                    states[idx, :, 0] = zf
        return out

    @staticmethod
    def apply_fast_spectral_warp_indep(samples, fs, intensity=0.5):
        """Applies a cascade of sweeping peaking EQs independently to Left and Right channels with fast rates (2.5Hz - 4.5Hz)."""
        if intensity <= 0.0:
            return samples
        num_samples = len(samples)
        is_stereo = (len(samples.shape) == 2)
        block_size = 2048
        num_blocks = int(np.ceil(num_samples / block_size))
        out = samples.copy()
        
        bands = [
            (4000.0, 9000.0, 2.0, 1.5, 2.8, 3.2),
            (9000.0, 16000.0, 2.2, 1.5, 3.8, 4.2)
        ]
        
        lfos_fc_l = []
        lfos_fc_r = []
        lfos_gain_l = []
        lfos_gain_r = []
        for min_fc, max_fc, max_g, Q, r_fc, r_g in bands:
            lfos_fc_l.append(AudioProcessor.generate_random_walk_lfo(num_blocks, fs=1.0, cutoff_hz=r_fc))
            lfos_fc_r.append(AudioProcessor.generate_random_walk_lfo(num_blocks, fs=1.0, cutoff_hz=r_fc * 1.15))
            lfos_gain_l.append(AudioProcessor.generate_random_walk_lfo(num_blocks, fs=1.0, cutoff_hz=r_g))
            lfos_gain_r.append(AudioProcessor.generate_random_walk_lfo(num_blocks, fs=1.0, cutoff_hz=r_g * 1.15))
            
        states = np.zeros((len(bands), 2, 2 if is_stereo else 1), dtype=np.float32)
        
        for b in range(num_blocks):
            start = b * block_size
            end = min(start + block_size, num_samples)
            if start >= end:
                break
                
            for idx, (min_fc, max_fc, max_g, Q, r_fc, r_g) in enumerate(bands):
                if is_stereo:
                    # Left
                    fc_l = min_fc + (lfos_fc_l[idx][b] + 1.0) * 0.5 * (max_fc - min_fc)
                    gain_l = lfos_gain_l[idx][b] * (max_g * intensity)
                    b_l, a_l = AudioProcessor.get_peaking_eq_coeffs(fc_l, gain_l, Q, fs)
                    zi_l = states[idx, :, 0]
                    y_l, zf_l = lfilter(b_l, a_l, out[start:end, 0], zi=zi_l)
                    out[start:end, 0] = y_l
                    states[idx, :, 0] = zf_l
                    
                    # Right
                    fc_r = min_fc + (lfos_fc_r[idx][b] + 1.0) * 0.5 * (max_fc - min_fc)
                    gain_r = lfos_gain_r[idx][b] * (max_g * intensity)
                    b_r, a_r = AudioProcessor.get_peaking_eq_coeffs(fc_r, gain_r, Q, fs)
                    zi_r = states[idx, :, 1]
                    y_r, zf_r = lfilter(b_r, a_r, out[start:end, 1], zi=zi_r)
                    out[start:end, 1] = y_r
                    states[idx, :, 1] = zf_r
                else:
                    fc = min_fc + (lfos_fc_l[idx][b] + 1.0) * 0.5 * (max_fc - min_fc)
                    gain = lfos_gain_l[idx][b] * (max_g * intensity)
                    b_c, a_c = AudioProcessor.get_peaking_eq_coeffs(fc, gain, Q, fs)
                    zi = states[idx, :, 0]
                    y, zf = lfilter(b_c, a_c, out[start:end], zi=zi)
                    out[start:end] = y
                    states[idx, :, 0] = zf
        return out

    @staticmethod
    def apply_biquad_spectral_eraser_indep(samples, fs, intensity=0.7):
        """Applies a cascade of 9 fast, independently sweeping narrow peaking EQs
        independently to Left and Right channels. This creates a dense, time-varying
        magnitude filter comb that smears vocoder spectral lines with ZERO digital distortion.
        """
        if intensity <= 0.0:
            return samples
            
        num_samples = len(samples)
        is_stereo = (len(samples.shape) == 2)
        block_size = 2048
        num_blocks = int(np.ceil(num_samples / block_size))
        out = samples.copy()
        
        # 9 narrow bands covering the critical 3kHz - 16kHz range
        bands = [
            (3000.0, 3800.0, 5.0, 5.0, 4.5, 3.8),   # Band 1 (min_fc, max_fc, max_gain, Q, r_fc, r_g)
            (3800.0, 4700.0, 5.0, 5.0, 5.2, 4.7),   # Band 2
            (4700.0, 5800.0, 5.0, 5.0, 6.1, 5.5),   # Band 3
            (5800.0, 7000.0, 5.5, 5.0, 7.0, 6.3),   # Band 4
            (7000.0, 8400.0, 5.5, 5.0, 7.8, 7.2),   # Band 5
            (8400.0, 10000.0, 6.0, 5.0, 8.5, 8.0),  # Band 6
            (10000.0, 11800.0, 6.0, 5.0, 9.3, 8.8), # Band 7
            (11800.0, 13800.0, 6.5, 5.0, 10.2, 9.7),# Band 8
            (13800.0, 16000.0, 6.5, 5.0, 11.1, 10.5)# Band 9
        ]
        
        # Pre-generate independent LFOs for L/R channels for all bands
        lfos_fc_l = []
        lfos_fc_r = []
        lfos_gain_l = []
        lfos_gain_r = []
        
        for idx, (min_fc, max_fc, max_g, Q, r_fc, r_g) in enumerate(bands):
            # Left channel LFOs
            lfos_fc_l.append(AudioProcessor.generate_random_walk_lfo(num_blocks, fs=1.0, cutoff_hz=r_fc))
            lfos_gain_l.append(AudioProcessor.generate_random_walk_lfo(num_blocks, fs=1.0, cutoff_hz=r_g))
            
            # Right channel LFOs (different rates or seed offset to decouple channels)
            lfos_fc_r.append(AudioProcessor.generate_random_walk_lfo(num_blocks, fs=1.0, cutoff_hz=r_fc * 1.15))
            lfos_gain_r.append(AudioProcessor.generate_random_walk_lfo(num_blocks, fs=1.0, cutoff_hz=r_g * 1.15))
            
        # States array for filters: shape (num_bands, 2, num_channels)
        states = np.zeros((len(bands), 2, 2 if is_stereo else 1), dtype=np.float32)
        
        for b in range(num_blocks):
            start = b * block_size
            end = min(start + block_size, num_samples)
            if start >= end:
                break
                
            for idx, (min_fc, max_fc, max_g, Q, r_fc, r_g) in enumerate(bands):
                if is_stereo:
                    # --- Left Channel ---
                    fc_l = min_fc + (lfos_fc_l[idx][b] + 1.0) * 0.5 * (max_fc - min_fc)
                    gain_l = lfos_gain_l[idx][b] * (max_g * intensity)
                    b_l, a_l = AudioProcessor.get_peaking_eq_coeffs(fc_l, gain_l, Q, fs)
                    
                    zi_l = states[idx, :, 0]
                    y_l, zf_l = signal.lfilter(b_l, a_l, out[start:end, 0], zi=zi_l)
                    out[start:end, 0] = y_l
                    states[idx, :, 0] = zf_l
                    
                    # --- Right Channel ---
                    fc_r = min_fc + (lfos_fc_r[idx][b] + 1.0) * 0.5 * (max_fc - min_fc)
                    gain_r = lfos_gain_r[idx][b] * (max_g * intensity)
                    b_r, a_r = AudioProcessor.get_peaking_eq_coeffs(fc_r, gain_r, Q, fs)
                    
                    zi_r = states[idx, :, 1]
                    y_r, zf_r = signal.lfilter(b_r, a_r, out[start:end, 1], zi=zi_r)
                    out[start:end, 1] = y_r
                    states[idx, :, 1] = zf_r
                else:
                    fc = min_fc + (lfos_fc_l[idx][b] + 1.0) * 0.5 * (max_fc - min_fc)
                    gain = lfos_gain_l[idx][b] * (max_g * intensity)
                    b_c, a_c = AudioProcessor.get_peaking_eq_coeffs(fc, gain, Q, fs)
                    
                    zi = states[idx, :, 0]
                    y, zf = signal.lfilter(b_c, a_c, out[start:end], zi=zi)
                    out[start:end] = y
                    states[idx, :, 0] = zf
                    
        return out

    @staticmethod
    def apply_granular_scrambler(samples, fs, grain_size_ms=80.0, overlap=4, jitter_ms=0.8, pitch_jitter_cents=3.5, seed=42):
        """Chops the audio into overlapping grains, applies random micro-timing jitter
        and micro-pitch jitter to each grain, and reconstructs using overlap-add.
        """
        if jitter_ms <= 0.0 and pitch_jitter_cents <= 0.0:
            return samples
            
        num_samples = len(samples)
        is_stereo = (len(samples.shape) == 2)
        
        grain_len = int((grain_size_ms / 1000.0) * fs)
        if grain_len % 2 != 0:
            grain_len += 1
            
        hop_size = grain_len // overlap
        window = np.hanning(grain_len).astype(np.float32)
        
        out_len = num_samples + grain_len
        out = np.zeros((out_len, 2) if is_stereo else out_len, dtype=np.float32)
        win_sum = np.zeros(out_len, dtype=np.float32)
        
        num_hops = (num_samples - grain_len) // hop_size + 1
        
        # Pre-generate random jitters
        np.random.seed(seed)
        jitters_samples = np.random.uniform(-jitter_ms / 1000.0, jitter_ms / 1000.0, num_hops) * fs
        pitch_ratios = 2 ** (np.random.uniform(-pitch_jitter_cents / 1200.0, pitch_jitter_cents / 1200.0, num_hops))
        
        for h in range(num_hops):
            start = h * hop_size
            end = start + grain_len
            
            jitter = jitters_samples[h]
            pitch_ratio = pitch_ratios[h]
            
            center = start + grain_len / 2.0
            t_indices = np.arange(grain_len) - (grain_len / 2.0)
            src_indices = center + jitter + t_indices * pitch_ratio
            src_indices = np.clip(src_indices, 0, num_samples - 1)
            
            if is_stereo:
                grain = np.zeros((grain_len, 2), dtype=np.float32)
                for ch in range(2):
                    grain[:, ch] = AudioProcessor.cubic_interpolate(samples[:, ch], src_indices)
                grain_win = grain * window[:, np.newaxis]
            else:
                grain = AudioProcessor.cubic_interpolate(samples, src_indices)
                grain_win = grain * window
                
            out[start:end] += grain_win
            win_sum[start:end] += window
            
        win_sum_safe = np.where(win_sum > 1e-4, win_sum, 1.0)
        
        if is_stereo:
            out_normalized = out[:num_samples] / win_sum_safe[:num_samples, np.newaxis]
        else:
            out_normalized = out[:num_samples] / win_sum_safe[:num_samples]
            
        return out_normalized

    @staticmethod
    def apply_granular_scrambler_indep(samples, fs, grain_size_ms=80.0, overlap=4, jitter_ms=0.8, pitch_jitter_cents=3.5):
        """Applies independent granular scrambling to Left and Right channels for maximum phase mismatch."""
        if len(samples.shape) != 2:
            return AudioProcessor.apply_granular_scrambler(samples, fs, grain_size_ms, overlap, jitter_ms, pitch_jitter_cents, seed=42)
            
        out = np.zeros_like(samples)
        # Left channel - seed 42
        out[:, 0] = AudioProcessor.apply_granular_scrambler(samples[:, 0], fs, grain_size_ms, overlap, jitter_ms, pitch_jitter_cents, seed=42)
        # Right channel - seed 100
        out[:, 1] = AudioProcessor.apply_granular_scrambler(samples[:, 1], fs, grain_size_ms, overlap, jitter_ms, pitch_jitter_cents, seed=100)
        return out

    @staticmethod
    def apply_fft_spectral_blur(samples, fs, cutoff_hz=6.0, depth_db=3.5, seed=42):
        """Applies smooth, time-varying, independent magnitude perturbations 
        to each frequency bin in the STFT domain, while keeping phase 100% untouched.
        This shatters visual checkerboard patterns in the spectrogram with ZERO phase distortion.
        """
        if depth_db <= 0.0:
            return samples
            
        num_samples = len(samples)
        is_stereo = (len(samples.shape) == 2)
        
        nperseg = 1024
        noverlap = 768 # 75% overlap for high time resolution and smooth reconstruction
        
        if is_stereo:
            out = np.zeros_like(samples)
            for ch in range(2):
                ch_data = samples[:, ch]
                f, t_grid, Zxx = signal.stft(ch_data, fs=fs, nperseg=nperseg, noverlap=noverlap)
                mag = np.abs(Zxx)
                phase = np.angle(Zxx)
                
                # Generate random noise grid
                np.random.seed(seed + ch * 100)
                noise = np.random.uniform(-1.0, 1.0, Zxx.shape).astype(np.float32)
                
                # Low-pass filter the noise along the time axis (axis=1) to make it smooth (LFO-like)
                # Time resolution of STFT: dt = (nperseg - noverlap) / fs = 256 / 44100 = 5.8ms
                fs_t = fs / (nperseg - noverlap)
                nyq_t = 0.5 * fs_t
                b, a = signal.butter(2, cutoff_hz / nyq_t, btype='low')
                
                # Apply filter along time axis
                smooth_noise = signal.lfilter(b, a, noise, axis=1)
                
                # Normalize smooth noise to peak around +/- 1.0
                std_noise = np.std(smooth_noise, axis=1, keepdims=True) + 1e-8
                smooth_noise = (smooth_noise / std_noise) * 0.5
                smooth_noise = np.clip(smooth_noise, -1.0, 1.0)
                
                # Scale to amplitude factor (e.g. +/- depth_db)
                depth_factor = 10 ** (depth_db / 20.0) - 1.0
                modulation = 1.0 + smooth_noise * depth_factor
                
                # Apply modulation to magnitude
                mag_mod = mag * modulation
                
                # Reconstruct complex spectrogram
                Zxx_mod = mag_mod * np.exp(1j * phase)
                
                # Inverse STFT
                _, ch_out = signal.istft(Zxx_mod, fs=fs, nperseg=nperseg, noverlap=noverlap)
                
                # Ensure length matches original
                if len(ch_out) < num_samples:
                    ch_out = np.pad(ch_out, (0, num_samples - len(ch_out)))
                else:
                    ch_out = ch_out[:num_samples]
                out[:, ch] = ch_out
                
            return out
        else:
            f, t_grid, Zxx = signal.stft(samples, fs=fs, nperseg=nperseg, noverlap=noverlap)
            mag = np.abs(Zxx)
            phase = np.angle(Zxx)
            
            np.random.seed(seed)
            noise = np.random.uniform(-1.0, 1.0, Zxx.shape).astype(np.float32)
            
            fs_t = fs / (nperseg - noverlap)
            nyq_t = 0.5 * fs_t
            b, a = signal.butter(2, cutoff_hz / nyq_t, btype='low')
            smooth_noise = signal.lfilter(b, a, noise, axis=1)
            
            std_noise = np.std(smooth_noise, axis=1, keepdims=True) + 1e-8
            smooth_noise = (smooth_noise / std_noise) * 0.5
            smooth_noise = np.clip(smooth_noise, -1.0, 1.0)
            
            depth_factor = 10 ** (depth_db / 20.0) - 1.0
            modulation = 1.0 + smooth_noise * depth_factor
            
            mag_mod = mag * modulation
            Zxx_mod = mag_mod * np.exp(1j * phase)
            
            _, out = signal.istft(Zxx_mod, fs=fs, nperseg=nperseg, noverlap=noverlap)
            if len(out) < num_samples:
                out = np.pad(out, (0, num_samples - len(out)))
            else:
                out = out[:num_samples]
            return out

    def process(self, in_file, out_file, params):
        """Executes the complete audio processing pipeline based on parameters."""
        # Load audio directly at its native frame rate
        audio = AudioSegment.from_file(in_file)
        if audio.frame_rate != 44100:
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
        
        # 1. Apply Dynamic Variable Speed Resampling (Warping tempo & pitch over time)
        speed = float(params.get('speed_shift', 1.015))
        intensity = float(params.get('drift_intensity', 0.5)) if params.get('temporal_drift', True) else 0.0
        samples = self.apply_variable_speed(samples, fs, base_speed=speed, drift_depth=0.012 * intensity)
        
        # 2. High-pass filter at 30Hz and Notch at 8100Hz (remove AI sub-bass and carrier watermarks)
        if params.get('watermark_eraser', True):
            samples = self.apply_butterworth_filter(samples, cutoff=30.0, fs=fs, btype='high', order=4)
            nyq = 0.5 * fs
            if 8100.0 < nyq:
                from scipy.signal import iirnotch
                b_notch, a_notch = iirnotch(8100.0, 35.0, fs)
                samples = lfilter(b_notch, a_notch, samples, axis=0)

        # 3. 3-Band Subtractive Crossover Split (JCAI V2.2)
        # - Low Band (< 250Hz): kept dry and centered (mono) to preserve kick/bass power.
        # - Mid Band (250Hz - 3000Hz): processed channel-identically with fast smearing filters.
        # - High Band (> 3000Hz): processed channel-independently with granular scrambler to mask AI.
        nyq = 0.5 * fs
        
        # A. Split Low Band (< 250Hz)
        sos_low = butter(4, 250.0 / nyq, btype='low', output='sos')
        is_stereo = (len(samples.shape) == 2)
        if is_stereo:
            low = np.stack([sosfilt(sos_low, samples[:, 0]), sosfilt(sos_low, samples[:, 1])], axis=1)
        else:
            low = sosfilt(sos_low, samples)
            
        # Apply timing jitter to Low Band channel-identically to break Kick/Bass rigid grid
        if params.get('temporal_drift', True):
            low = self.apply_temporal_drift(low, fs, rate=2.0, max_drift_ms=12.0 * intensity)
            
        mid_high = samples - low # Subtractive split
        
        # B. Split Mid and High at 3000Hz (Lowered to keep Mid band clean of granular smearing)
        crossover_mid_high = 3000.0
        sos_mid = butter(4, crossover_mid_high / nyq, btype='low', output='sos')
        if is_stereo:
            mid = np.stack([sosfilt(sos_mid, mid_high[:, 0]), sosfilt(sos_mid, mid_high[:, 1])], axis=1)
        else:
            mid = sosfilt(sos_mid, mid_high)
            
        high = mid_high - mid # Subtractive split
        
        # --- A. PROCESS MID BAND (Channel-Identical) ---
        # A1. Mid Fast Timing Jitter (Channel-Identical: rate 2.5Hz, depth 10ms)
        if params.get('temporal_drift', True):
            mid = self.apply_fast_temporal_jitter_identical(mid, fs, rate=2.5, max_drift_ms=10.0 * intensity)
        # A2. Mid Fast Pitch Vibrato (Channel-Identical: rate 6.0Hz, depth 0.00018)
        eraser_int = float(params.get('eraser_intensity', 0.5)) if params.get('watermark_eraser', True) else 0.0
        mid = self.apply_fast_vibrato_identical(mid, fs, rate=6.0, depth=0.00018 * eraser_int)
        # A3. Mid Frequency Shift (Channel-Identical, tiny shift e.g. 1.0Hz)
        if params.get('watermark_eraser', True):
            mid = self.apply_frequency_shifter(mid, fs, shift_l=1.0 * eraser_int, shift_r=1.0 * eraser_int)
        # A4. Mid Fast Peaking EQ Sweep (Channel-Identical: Q=1.5, sweeps at 1.8Hz - 3.2Hz)
        mid = self.apply_fast_spectral_warp_identical(mid, fs, intensity=eraser_int)
        # A5. Mid Saturation (Mid-range tube saturation drive)
        if params.get('singer_humanizer', True):
            drive = params.get('saturation_drive', 1.3)
            mid = self.apply_saturation(mid, fs, drive=drive)

        # --- B. PROCESS HIGH BAND (Channel-Independent) ---
        # B1. High Frequency Shift (Channel-Independent: Left 1.8Hz, Right 2.4Hz)
        if params.get('watermark_eraser', True):
            high = self.apply_frequency_shifter_indep(high, fs, shift_l=1.8 * eraser_int, shift_r=2.4 * eraser_int)
        # B2. High Fast Timing Jitter (Channel-Independent L/R: rate 2.5Hz / 3.2Hz, depth 25ms)
        if params.get('temporal_drift', True):
            high = self.apply_temporal_drift_indep(high, fs, rate_l=2.5, rate_r=3.2, max_drift_ms=25.0 * intensity)
        # B3. High Fast Pitch Vibrato (Channel-Independent L/R: rate 5.8Hz / 6.5Hz, depth 0.00035)
        high = self.apply_wow_flutter_indep(high, fs, rate_l=5.8, rate_r=6.5, depth=0.00035 * eraser_int)
        # B4. JCAI V3.0 FFT-Domain Magnitude Spectral Blur (Zero phase distortion, pristine vocal protection)
        high = self.apply_fft_spectral_blur(
            high, fs,
            cutoff_hz=6.0,
            depth_db=3.5 * eraser_int,
            seed=42
        )
        # B5. High Fast Peaking EQ Sweep (Channel-Independent: rate 3.0Hz / 4.0Hz)
        high = self.apply_fast_spectral_warp_indep(high, fs, intensity=eraser_int * 1.2)
        # B6. High Allpass Cascade (Channel-Independent: Left 8 stages, Right 8 stages with diff coeffs)
        if params.get('watermark_eraser', True):
            high = self.apply_dynamic_allpass_cascade_indep(high, fs, num_stages=8, intensity=eraser_int)

        # --- C. RECOMBINE BANDS ---
        samples = low + mid + high

        # 4. Global Gain Humanizer (RMS profile disruption)
        if params.get('gain_humanizer', True):
            gain_int = float(params.get('gain_intensity', 0.5))
            samples = self.apply_gain_humanizer(samples, fs, intensity=gain_int)
            samples = self.apply_multiband_gain_humanizer(samples, fs, intensity=gain_int)

        # 5. Global Transient Softener (Softens drum attacks)
        if params.get('apply_transient_softener', True):
            transient_softness = float(params.get('transient_softness', 0.6))
            samples = self.apply_transient_softener(samples, fs, intensity=transient_softness)

        # 6. Apply Room Reverb (early reflections to blur temporal/vocoder blocks)
        if params.get('apply_reverb', True):
            wet = params.get('reverb_wet', 0.04)
            samples = self.apply_room_reverb(samples, fs, wet=wet)

        # 7. Apply Broadband Tape Hiss
        if params.get('apply_hiss', True):
            hiss_level = params.get('hiss_level', 0.0006)
            samples = self.apply_tape_hiss(samples, fs, hiss_level=hiss_level)

        # 8. Intermediate MP3 Transcode (to destroy phase-locked watermarking patterns)
        if params.get('transcode_mp3', False):
            temp_mp3 = tempfile.NamedTemporaryFile(suffix=".mp3", delete=False)
            temp_mp3_path = temp_mp3.name
            temp_mp3.close()
            
            try:
                bitrate = params.get('mp3_bitrate', '320k')
                self.save_audio(samples, fs, sample_width, channels, dtype, temp_mp3_path, format="mp3", mp3_bitrate=bitrate)
                samples, fs, sample_width, channels, dtype = self.load_audio(temp_mp3_path)
            finally:
                if os.path.exists(temp_mp3_path):
                    os.remove(temp_mp3_path)

        # 9. Bass Booster
        if params.get('bass_booster', True):
            boost_db = params.get('bass_boost_db', 2.5)
            samples = self.apply_bass_boost(samples, fs, boost_db=boost_db)

        # 10. High-frequency Exciter / Enhancer
        if params.get('high_exciter', False):
            exciter_db = params.get('high_exciter_db', 2.0)
            samples = self.apply_high_exciter(samples, fs, boost_db=exciter_db)

        # 11. Stereo Widening (Mastering step)
        if params.get('stereo_widener', True):
            width = params.get('stereo_width', 1.25)
            samples = self.apply_stereo_widening(samples, width=width)

        # 12. Envelope-Tracked Noise Masking (Spec-Flatness disruption)
        if params.get('noise_mask', False):
            noise_vol = params.get('noise_volume', 0.002)
            noise_type = params.get('noise_type', 'pink')
            samples = self.apply_noise_mask(samples, fs, intensity=noise_vol, noise_type=noise_type)

        # 13. Final Limiter
        samples = np.clip(samples, -0.98, 0.98)
                    
        # Save to final path (strips metadata)
        out_format = params.get('out_format', 'mp3')
        final_bitrate = params.get('final_bitrate', '320k')
        self.save_audio(samples, fs, sample_width, channels, dtype, out_file, format=out_format, mp3_bitrate=final_bitrate)
        
        return out_file
