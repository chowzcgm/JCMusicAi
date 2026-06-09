document.addEventListener('DOMContentLoaded', () => {
    // API Base Resolution for local vs production
    const getApiBase = () => {
        const host = window.location.hostname;
        if (host === 'localhost' || host === '127.0.0.1' || host.startsWith('192.168.') || host.startsWith('10.') || host.startsWith('172.')) {
            return 'api/';
        }
        return '/musicai/api/';
    };
    const apiBase = getApiBase();

    // Elements
    const dropZone = document.getElementById('drop_zone');
    const fileInput = document.getElementById('file_input');
    const workspaceDetails = document.getElementById('workspace_details');
    const songNameDisplay = document.getElementById('current_song_name');
    const songSizeDisplay = document.getElementById('current_song_size');
    const processBtn = document.getElementById('process_btn');
    const resetBtn = document.getElementById('reset_btn');
    const resetParamsBtn = document.getElementById('reset_params_btn');
    
    // Waveform Elements
    const playOriginalBtn = document.getElementById('play_original_btn');
    const playProcessedBtn = document.getElementById('play_processed_btn');
    const timeOriginal = document.getElementById('time_original');
    const timeProcessed = document.getElementById('time_processed');
    const processedBlock = document.getElementById('processed_block');
    const syncBar = document.getElementById('sync_bar');
    const syncPlayBtn = document.getElementById('sync_play_btn');
    const masterVolume = document.getElementById('master_volume');
    
    // Overlay & Panels
    const processingOverlay = document.getElementById('processing_overlay');
    const progressStepText = document.getElementById('progress_step');
    const successPanel = document.getElementById('success_panel');
    const downloadLink = document.getElementById('download_link');
    
    // Controls State Toggles & Sliders
    const controls = {
        watermark_eraser: {
            toggle: document.getElementById('watermark_eraser'),
            container: document.getElementById('eraser_intensity_container'),
            slider: document.getElementById('eraser_intensity'),
            value: document.getElementById('eraser_intensity_val'),
            suffix: ''
        },
        speed_shift: {
            slider: document.getElementById('speed_shift'),
            value: document.getElementById('speed_shift_val'),
            suffix: '',
            isPercent: true
        },
        temporal_drift: {
            toggle: document.getElementById('temporal_drift'),
            container: document.getElementById('drift_intensity_container'),
            slider: document.getElementById('drift_intensity'),
            value: document.getElementById('drift_intensity_val'),
            suffix: ''
        },
        apply_transient_softener: {
            toggle: document.getElementById('apply_transient_softener'),
            container: document.getElementById('transient_softness_container'),
            slider: document.getElementById('transient_softness'),
            value: document.getElementById('transient_softness_val'),
            suffix: ''
        },
        gain_humanizer: {
            toggle: document.getElementById('gain_humanizer'),
            container: document.getElementById('gain_intensity_container'),
            slider: document.getElementById('gain_intensity'),
            value: document.getElementById('gain_intensity_val'),
            suffix: ''
        },
        singer_humanizer: {
            toggle: document.getElementById('singer_humanizer'),
            container: document.getElementById('saturation_drive_container'),
            slider: document.getElementById('saturation_drive'),
            value: document.getElementById('saturation_drive_val'),
            suffix: ''
        },
        high_exciter: {
            toggle: document.getElementById('high_exciter'),
            container: document.getElementById('high_exciter_db_container'),
            slider: document.getElementById('high_exciter_db'),
            value: document.getElementById('high_exciter_db_val'),
            suffix: ' dB'
        },
        bass_booster: {
            toggle: document.getElementById('bass_booster'),
            container: document.getElementById('bass_boost_db_container'),
            slider: document.getElementById('bass_boost_db'),
            value: document.getElementById('bass_boost_db_val'),
            suffix: ' dB'
        },
        stereo_widener: {
            toggle: document.getElementById('stereo_widener'),
            container: document.getElementById('stereo_width_container'),
            slider: document.getElementById('stereo_width'),
            value: document.getElementById('stereo_width_val'),
            suffix: ''
        },
        apply_reverb: {
            toggle: document.getElementById('apply_reverb'),
            container: document.getElementById('reverb_wet_container'),
            slider: document.getElementById('reverb_wet'),
            value: document.getElementById('reverb_wet_val'),
            suffix: ''
        },
        apply_hiss: {
            toggle: document.getElementById('apply_hiss'),
            container: document.getElementById('hiss_level_container'),
            slider: document.getElementById('hiss_level'),
            value: document.getElementById('hiss_level_val'),
            suffix: ''
        },
        noise_mask: {
            toggle: document.getElementById('noise_mask'),
            container: document.getElementById('noise_volume_container'),
            slider: document.getElementById('noise_volume'),
            value: document.getElementById('noise_volume_val'),
            suffix: '',
            select: document.getElementById('noise_type')
        },
        transcode_mp3: {
            toggle: document.getElementById('transcode_mp3'),
            container: document.getElementById('mp3_bitrate_container'),
            select: document.getElementById('mp3_bitrate')
        }
    };
    
    const outFormatSelect = document.getElementById('out_format');
    const finalBitrateSelect = document.getElementById('final_bitrate');
    const finalBitrateContainer = document.getElementById('final_bitrate_container');

    // Global App Variables
    let currentUploadedFilename = '';
    let currentUploadedUrl = '';
    let currentProcessedUrl = '';
    let isProcessing = false;
    let syncMode = false;
    let originalDuration = 0;
    let processedDuration = 0;

    // WaveSurfer Instances
    let wavesurferOriginal = null;
    let wavesurferProcessed = null;

    // 1. Initialise Control Event Listeners (Sliders & Toggles)
    function setupControls() {
        Object.keys(controls).forEach(key => {
            const group = controls[key];
            
            // Slider value updating
            if (group.slider && group.value) {
                group.slider.addEventListener('input', (e) => {
                    if (group.isPercent) {
                        const val = parseFloat(e.target.value);
                        const pct = ((val - 1.0) * 100).toFixed(1);
                        const sign = val > 1.0 ? '+' : '';
                        group.value.textContent = `${sign}${pct}%`;
                    } else {
                        group.value.textContent = e.target.value + group.suffix;
                    }
                });
            }
            
            // Toggle disabling/enabling container styles
            if (group.toggle) {
                group.toggle.addEventListener('change', () => {
                    const parentGroup = group.toggle.closest('.control-group');
                    if (group.toggle.checked) {
                        parentGroup.classList.remove('disabled');
                    } else {
                        parentGroup.classList.add('disabled');
                    }
                });
            }
        });

        // Toggle Export Bitrate Container based on Output Format selection
        outFormatSelect.addEventListener('change', () => {
            if (outFormatSelect.value === 'wav') {
                finalBitrateContainer.style.opacity = '0.3';
                finalBitrateContainer.style.pointerEvents = 'none';
            } else {
                finalBitrateContainer.style.opacity = '1';
                finalBitrateContainer.style.pointerEvents = 'auto';
            }
        });
    }

    // 2. WaveSurfer Setup
    function initWaveSurfers(originalUrl) {
        // Destroy existing instances if any
        if (wavesurferOriginal) wavesurferOriginal.destroy();
        if (wavesurferProcessed) wavesurferProcessed.destroy();
        
        playOriginalBtn.innerHTML = '<i class="fa-solid fa-play"></i>';
        playProcessedBtn.innerHTML = '<i class="fa-solid fa-play"></i>';
        timeOriginal.textContent = '0:00 / 0:00';
        timeProcessed.textContent = '0:00 / 0:00';
        processedBlock.classList.add('disabled');
        syncBar.classList.add('hidden');
        successPanel.classList.add('hidden');
        currentProcessedUrl = '';

        // Original Waveform Visualiser
        wavesurferOriginal = WaveSurfer.create({
            container: '#waveform_original',
            waveColor: '#1e293b',
            progressColor: '#3b82f6',
            cursorColor: '#60a5fa',
            cursorWidth: 2,
            height: 70,
            barWidth: 2,
            barGap: 2,
            responsive: true,
            normalize: true
        });

        // Load Audio
        wavesurferOriginal.load(originalUrl);

        // Event listeners for Original
        wavesurferOriginal.on('ready', () => {
            originalDuration = wavesurferOriginal.getDuration();
            timeOriginal.textContent = `0:00 / ${formatTime(originalDuration)}`;
            wavesurferOriginal.setVolume(masterVolume.value);
        });

        wavesurferOriginal.on('audioprocess', (time) => {
            timeOriginal.textContent = `${formatTime(time)} / ${formatTime(originalDuration)}`;
            if (syncMode && wavesurferProcessed && wavesurferProcessed.isPlaying() === false) {
                // Keep positions synchronized
                syncPlayheads();
            }
        });

        wavesurferOriginal.on('seeking', () => {
            if (syncMode && wavesurferProcessed) {
                const progress = wavesurferOriginal.getCurrentTime() / originalDuration;
                wavesurferProcessed.setTime(progress * processedDuration);
            }
        });

        wavesurferOriginal.on('play', () => {
            playOriginalBtn.innerHTML = '<i class="fa-solid fa-pause"></i>';
            if (syncMode && wavesurferProcessed && !wavesurferProcessed.isPlaying()) {
                wavesurferProcessed.play();
            }
        });

        wavesurferOriginal.on('pause', () => {
            playOriginalBtn.innerHTML = '<i class="fa-solid fa-play"></i>';
            if (syncMode && wavesurferProcessed && wavesurferProcessed.isPlaying()) {
                wavesurferProcessed.pause();
            }
        });

        wavesurferOriginal.on('finish', () => {
            playOriginalBtn.innerHTML = '<i class="fa-solid fa-play"></i>';
        });

        // Setup Play/Pause handler
        playOriginalBtn.onclick = () => {
            if (wavesurferOriginal.isPlaying()) {
                wavesurferOriginal.pause();
            } else {
                wavesurferOriginal.play();
            }
        };
    }

    function initProcessedWaveSurfer(processedUrl) {
        if (wavesurferProcessed) wavesurferProcessed.destroy();
        
        wavesurferProcessed = WaveSurfer.create({
            container: '#waveform_processed',
            waveColor: '#0f172a',
            progressColor: '#06b6d4',
            cursorColor: '#22d3ee',
            cursorWidth: 2,
            height: 70,
            barWidth: 2,
            barGap: 2,
            responsive: true,
            normalize: true
        });

        wavesurferProcessed.load(processedUrl);

        wavesurferProcessed.on('ready', () => {
            processedDuration = wavesurferProcessed.getDuration();
            timeProcessed.textContent = `0:00 / ${formatTime(processedDuration)}`;
            processedBlock.classList.remove('disabled');
            syncBar.classList.remove('hidden');
            wavesurferProcessed.setVolume(masterVolume.value);
            
            // Unmute/Mute settings for A/B testing
            // Default: Original plays, Processed is muted so user can toggle back and forth or hear diff
            wavesurferProcessed.setMuted(true);
        });

        wavesurferProcessed.on('audioprocess', (time) => {
            timeProcessed.textContent = `${formatTime(time)} / ${formatTime(processedDuration)}`;
        });

        wavesurferProcessed.on('seeking', () => {
            if (syncMode && wavesurferOriginal) {
                const progress = wavesurferProcessed.getCurrentTime() / processedDuration;
                wavesurferOriginal.setTime(progress * originalDuration);
            }
        });

        wavesurferProcessed.on('play', () => {
            playProcessedBtn.innerHTML = '<i class="fa-solid fa-pause"></i>';
            if (syncMode && wavesurferOriginal && !wavesurferOriginal.isPlaying()) {
                wavesurferOriginal.play();
            }
        });

        wavesurferProcessed.on('pause', () => {
            playProcessedBtn.innerHTML = '<i class="fa-solid fa-play"></i>';
            if (syncMode && wavesurferOriginal && wavesurferOriginal.isPlaying()) {
                wavesurferOriginal.pause();
            }
        });

        wavesurferProcessed.on('finish', () => {
            playProcessedBtn.innerHTML = '<i class="fa-solid fa-play"></i>';
        });

        playProcessedBtn.onclick = () => {
            if (wavesurferProcessed.isPlaying()) {
                wavesurferProcessed.pause();
            } else {
                // If not synced, play solo and unmute
                if (!syncMode) {
                    wavesurferOriginal.pause();
                    wavesurferProcessed.setMuted(false);
                }
                wavesurferProcessed.play();
            }
        };
    }

    function syncPlayheads() {
        const timeRatio = wavesurferOriginal.getCurrentTime() / originalDuration;
        wavesurferProcessed.setTime(timeRatio * processedDuration);
    }

    // Sync Comparison Logic (A/B testing)
    syncPlayBtn.onclick = () => {
        syncMode = !syncMode;
        if (syncMode) {
            syncPlayBtn.classList.add('btn-primary');
            syncPlayBtn.classList.remove('btn-secondary');
            syncPlayBtn.innerHTML = '<i class="fa-solid fa-shuffle"></i> 正在同步播放 (Processed已静音)';
            
            // Keep original audibly playing, and play processed in background silent
            wavesurferProcessed.setMuted(true);
            wavesurferOriginal.setMuted(false);
            
            // Sync current playhead
            syncPlayheads();
            
            // Align states
            if (wavesurferOriginal.isPlaying()) {
                wavesurferProcessed.play();
            } else {
                wavesurferProcessed.pause();
            }
            
            // Add click listeners to waveform boxes to toggle solo A/B instantly
            document.getElementById('waveform_original').style.cursor = 'pointer';
            document.getElementById('waveform_processed').style.cursor = 'pointer';
        } else {
            syncPlayBtn.classList.remove('btn-primary');
            syncPlayBtn.classList.add('btn-secondary');
            syncPlayBtn.innerHTML = '<i class="fa-solid fa-forward-step"></i> 同步对比播放 (Original vs Processed)';
            
            wavesurferProcessed.setMuted(false);
            wavesurferOriginal.setMuted(false);
            
            document.getElementById('waveform_original').style.cursor = '';
            document.getElementById('waveform_processed').style.cursor = '';
        }
    };

    // A/B instant swap when clicking waveforms in Sync Mode
    document.getElementById('waveform_original').onclick = (e) => {
        if (syncMode && wavesurferOriginal && wavesurferProcessed) {
            e.stopPropagation(); // prevent seek interference
            wavesurferOriginal.setMuted(false);
            wavesurferProcessed.setMuted(true);
            syncPlayBtn.textContent = '正在播放: 原始音轨';
        }
    };

    document.getElementById('waveform_processed').onclick = (e) => {
        if (syncMode && wavesurferOriginal && wavesurferProcessed) {
            e.stopPropagation();
            wavesurferOriginal.setMuted(true);
            wavesurferProcessed.setMuted(false);
            syncPlayBtn.textContent = '正在播放: 净化过审版本';
        }
    };

    // Volume adjustment
    masterVolume.oninput = (e) => {
        const vol = parseFloat(e.target.value);
        if (wavesurferOriginal) wavesurferOriginal.setVolume(vol);
        if (wavesurferProcessed) wavesurferProcessed.setVolume(vol);
    };

    // 3. Upload File Management
    function handleFiles(files) {
        if (files.length === 0) return;
        const file = files[0];
        
        // Show progress styling in dropZone
        dropZone.classList.add('dragover');
        dropZone.querySelector('h3').textContent = '正在上传文件，请稍候...';
        
        const formData = new FormData();
        formData.append('file', file);
        
        fetch(apiBase + 'upload', {
            method: 'POST',
            body: formData
        })
        .then(res => res.json())
        .then(data => {
            dropZone.classList.remove('dragover');
            dropZone.querySelector('h3').innerHTML = '将音频拖拽到此处，或<span>点击浏览</span>';
            
            if (data.success) {
                currentUploadedFilename = data.filename;
                currentUploadedUrl = data.url;
                
                // Update Workspace Details Card
                songNameDisplay.textContent = data.original_name;
                songSizeDisplay.textContent = `大小: ${(file.size / (1024 * 1024)).toFixed(2)} MB`;
                
                dropZone.classList.add('hidden');
                workspaceDetails.classList.remove('hidden');
                
                // Initialize Waveforms
                initWaveSurfers(data.url);
            } else {
                alert(`上传失败: ${data.error || '未知错误'}`);
            }
        })
        .catch(err => {
            dropZone.classList.remove('dragover');
            dropZone.querySelector('h3').innerHTML = '将音频拖拽到此处，或<span>点击浏览</span>';
            alert(`上传出错: ${err.message}`);
        });
    }

    // Drag and drop setup
    dropZone.onclick = () => fileInput.click();
    fileInput.onchange = (e) => handleFiles(e.target.files);
    
    dropZone.ondragover = (e) => {
        e.preventDefault();
        dropZone.classList.add('dragover');
    };
    
    dropZone.ondragleave = () => {
        dropZone.classList.remove('dragover');
    };
    
    dropZone.ondrop = (e) => {
        e.preventDefault();
        dropZone.classList.remove('dragover');
        handleFiles(e.dataTransfer.files);
    };

    // 4. API Request for Audio Processing
    processBtn.onclick = () => {
        if (!currentUploadedFilename || isProcessing) return;
        
        isProcessing = true;
        processingOverlay.classList.remove('hidden');
        successPanel.classList.add('hidden');
        
        // Animated loading steps
        const processSteps = [
            "正在加载音频数据并生成频谱波形...",
            "正在通过4阶巴特沃斯高通滤波器移除AI次低频畸变...",
            "正在通过高精度包络跟踪进行瞬态羽化平移，平滑硬质敲击感...",
            "正在对相位载体实施双通道非均匀平移，打碎Suno/Udio数字指纹...",
            "正在对声场施加非均匀Wow-Flutter带速微调，打破神经网络时序对齐...",
            "正在应用非对称电子管温暖饱和模拟，重构真人谐波质感...",
            "正在部署 5 频段独立双通道动态 sweep EQ 以擦除 Mel 谱指纹...",
            "正在通过智能空间脉冲卷积微调早期反射以模糊 AI 时间边界...",
            "正在添加模拟磁带底噪抖动以覆盖微观数字空洞...",
            "正在拓宽中高频 Side 声道声场，增强发行级母带立体声度...",
            "正在封装合并音轨并清除 Forensic 源数据与 forensic 标签...",
            "正在导出高码率无水印净化音频..."
        ];
        
        let stepIdx = 0;
        progressStepText.textContent = processSteps[0];
        
        const stepInterval = setInterval(() => {
            if (stepIdx < processSteps.length - 1) {
                stepIdx++;
                progressStepText.textContent = processSteps[stepIdx];
            }
        }, 1500);

        // Gather UI Parameters
        const payload = {
            filename: currentUploadedFilename,
            watermark_eraser: controls.watermark_eraser.toggle.checked,
            eraser_intensity: controls.watermark_eraser.toggle.checked ? controls.watermark_eraser.slider.value : 0.0,
            
            speed_shift: controls.speed_shift.slider.value,
            
            temporal_drift: controls.temporal_drift.toggle.checked,
            drift_intensity: controls.temporal_drift.toggle.checked ? controls.temporal_drift.slider.value : 0.0,
            
            apply_transient_softener: controls.apply_transient_softener.toggle.checked,
            transient_softness: controls.apply_transient_softener.toggle.checked ? controls.apply_transient_softener.slider.value : 0.0,
            
            gain_humanizer: controls.gain_humanizer.toggle.checked,
            gain_intensity: controls.gain_humanizer.toggle.checked ? controls.gain_humanizer.slider.value : 0.0,
            
            singer_humanizer: controls.singer_humanizer.toggle.checked,
            saturation_drive: controls.singer_humanizer.toggle.checked ? controls.singer_humanizer.slider.value : 1.0,
            
            high_exciter: controls.high_exciter.toggle.checked,
            high_exciter_db: controls.high_exciter.toggle.checked ? controls.high_exciter.slider.value : 0.0,
            
            bass_booster: controls.bass_booster.toggle.checked,
            bass_boost_db: controls.bass_booster.toggle.checked ? controls.bass_booster.slider.value : 0.0,
            
            stereo_widener: controls.stereo_widener.toggle.checked,
            stereo_width: controls.stereo_widener.toggle.checked ? controls.stereo_widener.slider.value : 1.0,
            
            noise_mask: controls.noise_mask.toggle.checked,
            noise_volume: controls.noise_mask.toggle.checked ? controls.noise_mask.slider.value : 0.0,
            noise_type: controls.noise_mask.toggle.checked ? controls.noise_mask.select.value : 'pink',
            
            transcode_mp3: controls.transcode_mp3.toggle.checked,
            mp3_bitrate: controls.transcode_mp3.toggle.checked ? controls.transcode_mp3.select.value : '320k',
            
            apply_reverb: controls.apply_reverb.toggle.checked,
            reverb_wet: controls.apply_reverb.toggle.checked ? controls.apply_reverb.slider.value : 0.0,
            
            apply_hiss: controls.apply_hiss.toggle.checked,
            hiss_level: controls.apply_hiss.toggle.checked ? controls.apply_hiss.slider.value : 0.0,
            
            out_format: outFormatSelect.value,
            final_bitrate: finalBitrateSelect.value
        };

        fetch(apiBase + 'process', {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json'
            },
            body: JSON.stringify(payload)
        })
        .then(res => res.json())
        .then(data => {
            clearInterval(stepInterval);
            isProcessing = false;
            processingOverlay.classList.add('hidden');
            
            if (data.success) {
                currentProcessedUrl = data.url;
                
                // Initialize processed player
                initProcessedWaveSurfer(data.url);
                
                // Show Success & Download info
                successPanel.classList.remove('hidden');
                downloadLink.href = data.url;
                
                // Set downloadable original name
                const ext = outFormatSelect.value;
                const dotIdx = songNameDisplay.textContent.lastIndexOf('.');
                const baseName = dotIdx !== -1 ? songNameDisplay.textContent.substring(0, dotIdx) : songNameDisplay.textContent;
                downloadLink.setAttribute('download', `${baseName}_净化版.${ext}`);
                
                // Auto scroll to success panel
                successPanel.scrollIntoView({ behavior: 'smooth' });
            } else {
                alert(`音频处理失败: ${data.error || '未知错误'}`);
            }
        })
        .catch(err => {
            clearInterval(stepInterval);
            isProcessing = false;
            processingOverlay.classList.add('hidden');
            alert(`请求出错: ${err.message}`);
        });
    };

    // Reset layout for next file
    resetBtn.onclick = () => {
        currentUploadedFilename = '';
        currentUploadedUrl = '';
        currentProcessedUrl = '';
        
        if (wavesurferOriginal) wavesurferOriginal.destroy();
        if (wavesurferProcessed) wavesurferProcessed.destroy();
        
        wavesurferOriginal = null;
        wavesurferProcessed = null;
        
        workspaceDetails.classList.add('hidden');
        dropZone.classList.remove('hidden');
        fileInput.value = '';
    };

    // Reset Core parameters to default values
    if (resetParamsBtn) {
        resetParamsBtn.onclick = () => {
            const defaults = {
                watermark_eraser: { checked: true, value: '0.7' },
                speed_shift: { value: '1.015' },
                temporal_drift: { checked: true, value: '0.7' },
                apply_transient_softener: { checked: true, value: '0.6' },
                gain_humanizer: { checked: true, value: '0.6' },
                singer_humanizer: { checked: true, value: '1.3' },
                high_exciter: { checked: false, value: '2.5' },
                bass_booster: { checked: true, value: '2.0' },
                stereo_widener: { checked: true, value: '1.25' },
                apply_reverb: { checked: true, value: '0.035' },
                apply_hiss: { checked: true, value: '0.0003' },
                noise_mask: { checked: false, value: '0.002', select: 'pink' },
                transcode_mp3: { checked: false, select: '320k' }
            };

            Object.keys(defaults).forEach(key => {
                const group = controls[key];
                const def = defaults[key];
                
                if (group) {
                    if (group.toggle && 'checked' in def) {
                        group.toggle.checked = def.checked;
                        group.toggle.dispatchEvent(new Event('change'));
                    }
                    if (group.slider && 'value' in def) {
                        group.slider.value = def.value;
                        group.slider.dispatchEvent(new Event('input'));
                    }
                    if (group.select && 'select' in def) {
                        group.select.value = def.select;
                        group.select.dispatchEvent(new Event('change'));
                    }
                }
            });

            // Reset output format & final bitrate
            outFormatSelect.value = 'wav';
            outFormatSelect.dispatchEvent(new Event('change'));
            finalBitrateSelect.value = '320k';
        };
    }

    // 5. Helper Functions
    function formatTime(seconds) {
        const minutes = Math.floor(seconds / 60);
        const secs = Math.floor(seconds % 60);
        return `${minutes}:${secs < 10 ? '0' : ''}${secs}`;
    }

    // Start setup
    setupControls();
});
