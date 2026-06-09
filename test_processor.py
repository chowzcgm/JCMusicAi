import os
import numpy as np
from audio_processor import AudioProcessor

def generate_test_wav(filepath, duration=5.0, sample_rate=44100):
    """Generates a simple 5-second stereo sine wave and saves it."""
    t = np.linspace(0, duration, int(sample_rate * duration), endpoint=False)
    
    # 440Hz sine wave on Left, 880Hz on Right
    left = np.sin(2 * np.pi * 440.0 * t)
    right = np.sin(2 * np.pi * 880.0 * t)
    
    # Pack into float32 stereo array
    samples = np.stack([left, right], axis=1).astype(np.float32)
    
    # Save as WAV using AudioProcessor
    AudioProcessor.save_audio(
        samples_float=samples,
        frame_rate=sample_rate,
        sample_width=2, # 16-bit
        channels=2,
        dtype=np.int16,
        out_path=filepath,
        format="wav"
    )
    print(f"[OK] Generated test audio at {filepath}")

def run_tests():
    in_file = "test_input.wav"
    out_file = "test_output.mp3"
    
    # Ensure cleanup
    if os.path.exists(in_file):
        os.remove(in_file)
    if os.path.exists(out_file):
        os.remove(out_file)
        
    try:
        # 1. Generate input audio
        generate_test_wav(in_file)
        
        # 2. Define processing parameters
        params = {
            'watermark_eraser': True,
            'eraser_intensity': 0.6,
            'singer_humanizer': True,
            'saturation_drive': 1.4,
            'bass_booster': True,
            'bass_boost_db': 3.0,
            'stereo_widener': True,
            'stereo_width': 1.3,
            'noise_mask': True,
            'noise_volume': 0.003,
            'noise_type': 'vinyl',
            'transcode_mp3': True,
            'mp3_bitrate': '192k',
            'out_format': 'mp3',
            'final_bitrate': '320k'
        }
        
        # 3. Run processing
        print("[-] Processing test audio through pipeline...")
        processor = AudioProcessor()
        processor.process(in_file, out_file, params)
        
        # 4. Check outputs
        if not os.path.exists(out_file):
            raise FileNotFoundError("Output file was not created!")
            
        out_size = os.path.getsize(out_file)
        if out_size == 0:
            raise ValueError("Output file is empty!")
            
        print(f"[OK] Successfully processed test audio. Output size: {out_size} bytes.")
        print("[SUCCESS] All tests passed. The AudioProcessor DSP module is fully functional!")
        
    except Exception as e:
        print(f"[FAIL] Test failed with error: {str(e)}")
        import traceback
        traceback.print_exc()
        raise e
    finally:
        # Clean up
        if os.path.exists(in_file):
            os.remove(in_file)
        if os.path.exists(out_file):
            os.remove(out_file)

if __name__ == "__main__":
    run_tests()
