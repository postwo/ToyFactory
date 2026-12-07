/**
 * VITE_* 값(.env 의 비밀값·PC 별 값, config/*.yaml 의 상수)을 읽어 타입이 있는 설정 객체로 바꿉니다.
 * 값이 없거나 형식이 틀리면 시작할 때 바로 알 수 있도록 예외를 던집니다.
 */
type RawEnv = Readonly<Record<string, string | undefined>>;

export class EnvReader {
  constructor(private readonly source: RawEnv) {}

  string(key: string): string {
    const value = this.source[key]?.trim();
    if (!value) throw new Error(`환경변수 ${key} 가 설정되지 않았습니다. .env.example 과 config/*.yaml 을 참고하세요.`);
    return value;
  }

  /** 비어 있어도 되는 값 (예: 토큰을 아직 정하지 않았을 때) */
  optionalString(key: string, fallback = ''): string {
    return this.source[key]?.trim() || fallback;
  }

  number(key: string): number {
    const value = Number(this.string(key));
    if (!Number.isFinite(value)) throw new Error(`환경변수 ${key} 는 숫자여야 합니다.`);
    return value;
  }

  optionalNumber(key: string, fallback: number): number {
    return this.source[key]?.trim() ? this.number(key) : fallback;
  }

  /** 비어 있으면 fallback 을 쓰는 참/거짓 값 */
  optionalBoolean(key: string, fallback: boolean): boolean {
    return this.source[key]?.trim() ? this.boolean(key) : fallback;
  }

  /** 쉼표로 나눈 목록. 비어 있으면 fallback */
  optionalList(key: string, fallback: readonly string[]): readonly string[] {
    const items = this.optionalString(key).split(',').map((v) => v.trim()).filter(Boolean);
    return items.length > 0 ? items : fallback;
  }

  boolean(key: string): boolean {
    const value = this.string(key).toLowerCase();
    if (value === 'true' || value === '1') return true;
    if (value === 'false' || value === '0') return false;
    throw new Error(`환경변수 ${key} 는 true 또는 false 여야 합니다.`);
  }
}

export interface OllamaConfig {
  readonly host: string;
  readonly model: string;
  readonly numCtx: number;
  readonly timeoutMs: number;
  readonly retries: number;
}

export interface BridgeConfig {
  readonly host: string;
  readonly timeoutMs: number;
}

/** 저장된 분석 결과를 주는 AI 서버 (server/ai_server, GET /runs) */
export interface AiServerConfig {
  readonly host: string;
  /** GLR_AI_TOKEN 과 같은 값. 비어 있으면 결과를 읽지 못합니다. */
  readonly token: string;
  readonly timeoutMs: number;
  /** Claude Code 질문은 오래 걸린다 (대기열 + claude -p) */
  readonly chatTimeoutMs: number;
}

export interface AnalysisConfig {
  readonly dailyEscalationLimit: number;
  readonly minConfidence: number;
  readonly probeTimeoutMs: number;
}

export interface RosbridgeConfig {
  /** Unity 연동이나 로봇 카메라 중 하나라도 켜면 접속합니다. */
  readonly enabled: boolean;
  /** rosbridge_server WebSocket 주소 (PC 2) */
  readonly url: string;
  readonly reconnectMs: number;
}

export interface VideoConfig {
  readonly enabled: boolean;
  readonly topic: string;
  readonly type: string;
  readonly throttleMs: number;
  /** 마지막 프레임 수신 뒤 이 시간(ms)이 지나면 끊김으로 표시합니다. */
  readonly staleMs: number;
}

export interface UnityCameraConfig {
  /** VITE_UNITY_LINK_ENABLED 를 따릅니다. */
  readonly enabled: boolean;
  readonly topic: string;
  readonly type: string;
  /** 끄는 동안 명령을 보내는 최소 간격(ms) */
  readonly intervalMs: number;
  readonly degPerPixel: number;
  readonly panMPerPixel: number;
  /** 휠 한 칸의 확대 단계. 1 단계는 거리 절반 */
  readonly zoomStep: number;
  /** 초기 시점에서 벗어날 수 있는 범위: 위아래 각도(도), 확대 단계, 이동(m) */
  readonly pitchMinDeg: number;
  readonly pitchMaxDeg: number;
  readonly zoomLimit: number;
  readonly panLimitM: number;
}

/** 공정 관제: /state_event · /operator_command · 비상 정지 */
export interface ProcessConfig {
  readonly stateTopic: string;
  readonly commandTopic: string;
  /** 인식한 주문 카드 (glr_interfaces/CardOrder) */
  readonly cardTopic: string;
  /** 정지 확인에 쓰는 로봇 값 */
  readonly odometryTopic: string;
  readonly jointStatesTopic: string;
  /** Unity 가 보내는 디지털트윈 동기화 값 */
  readonly twinTopic: string;
  /** FR5 카메라의 초당 장수를 세는 토픽. 화면에 띄우는 영상 토픽 그대로 (sensor_msgs/CompressedImage) */
  readonly cameraFrameTopic: string;
  /** LIMO 라인 위치 (limo_msgs/LineError) */
  readonly lineErrorTopic: string;
  /** 인식 카메라 서버의 상태 (glr_interfaces/Health) */
  readonly cameraHealthTopic: string;
  /** 패킹 도구의 진행 보고 (std_msgs/String, JSON) */
  readonly packingReportTopic: string;
  /** 명령을 보낸 뒤 이 시간(ms) 안에 확인 사건이 없으면 응답 없음 */
  readonly commandTimeoutMs: number;
  readonly requestTimeoutMs: number;
  /** 메인 서버로 가는 프록시 경로 (vite.config.ts) */
  readonly mainServerPath: string;
}

/** AI 대화 탭 */
export interface VoiceConfig {
  /** 현재 주문을 다시 읽는 간격(ms) */
  readonly refreshMs: number;
  /** 순서 변경을 승인하지 않으면 취소하기까지의 초 */
  readonly confirmSeconds: number;
  /** AI 서버 voice.max_chars 를 넘으면 안 됩니다. */
  readonly maxChars: number;
  /** 마이크로 들어온 소리에서 말을 가려내는 기준 (features/voice/audio/VoiceActivity.ts) */
  readonly activity: {
    readonly minLevel: number;
    readonly noiseRatio: number;
    readonly minSpeechMs: number;
    readonly silenceMs: number;
    readonly maxMs: number;
  };
  /** 계속 들을 때 이름을 부른 말만 처리 */
  readonly requireName: boolean;
  /** 음성 인식이 이름을 다르게 적는 경우 */
  readonly nameAliases: readonly string[];
  /** 이름만 부른 뒤, 또는 답을 들은 뒤 이름 없이 말할 수 있는 초 */
  readonly followUpSeconds: number;
  /** 답을 들은 뒤에도 이름 없이 이어 말하게 할지 */
  readonly followUpAfterReply: boolean;
  /** 이어지는 대화로 AI 에 함께 보내는 최근 말의 수 */
  readonly historyTurns: number;
  /** "분석 결과"를 물었을 때 분석이 끝나기를 확인하는 간격과 한도(초) */
  readonly analysis: { readonly pollSeconds: number; readonly timeoutSeconds: number };
  /** 알아들은 말이 없으면 마이크를 끄기까지의 초 */
  readonly idleStopSeconds: number;
  /** 답을 소리 내어 읽기 (features/voice/audio/Speaker.ts) */
  readonly speech: {
    readonly enabled: boolean;
    /** server: AI 서버가 만든 소리(voice.tts), browser: 브라우저 내장 음성. 아래 lang·voiceName·rate 는 browser 용 */
    readonly engine: 'server' | 'browser';
    readonly lang: string;
    readonly voiceName: string;
    readonly rate: number;
    readonly tailMs: number;
  };
  /** 화면의 시작·정지·비상 정지 버튼에 해당하는 말 (features/voice/domain/command.ts) */
  readonly control: {
    readonly enabled: boolean;
    readonly estop: readonly string[];
    readonly stopNow: readonly string[];
    readonly notCommand: readonly string[];
    readonly pause: readonly string[];
    readonly start: readonly string[];
    readonly resume: readonly string[];
  };
  /** 답을 읽는 중에도 마이크를 열어 두고 멈추라는 말을 받을지 */
  readonly bargeIn: boolean;
  /** 읽는 중에 이 말이면 읽기만 멈춥니다 (말 전체가 같아야 함) */
  readonly hush: readonly string[];
  /** 계속 들을 때 비상 정지·정지도 이름을 불러야 받을지 */
  readonly stopNeedsName: boolean;
  /** 시작·재개를 말로 승인할 때 이름까지 불러야 할지 */
  readonly motionNeedsName: boolean;
  /** 확인을 기다릴 때 승인·취소로 인정하는 말 */
  readonly yes: readonly string[];
  readonly no: readonly string[];
}

export interface AppConfig {
  readonly voice: VoiceConfig;
  readonly process: ProcessConfig;
  readonly ollama: OllamaConfig;
  readonly bridge: BridgeConfig;
  readonly aiServer: AiServerConfig;
  readonly analysis: AnalysisConfig;
  readonly rosbridge: RosbridgeConfig;
  readonly unityVideo: VideoConfig;
  readonly unityCamera: UnityCameraConfig;
  /** 로봇 카메라. 형식과 주기는 전체 보기 영상(unityVideo)과 같고, 토픽과 켜짐 여부가 다릅니다. */
  readonly limoCamera: VideoConfig;
  readonly fr5Camera: VideoConfig;
  /** PC 에 꽂은 고정 웹캠 */
  readonly webcamCamera: VideoConfig;
}

export function loadConfig(env: EnvReader = new EnvReader(import.meta.env)): AppConfig {
  const unityEnabled = env.boolean('VITE_UNITY_LINK_ENABLED');
  // 비워 두면 예전처럼 Unity 연동 값을 따릅니다.
  const robotCameraEnabled = env.optionalBoolean('VITE_ROBOT_CAMERA_ENABLED', unityEnabled);
  const unityVideo = loadVideo(env, unityEnabled);
  const robotVideo = { ...unityVideo, enabled: robotCameraEnabled };
  return {
    process: loadProcess(env),
    voice: loadVoice(env),
    ollama: {
      host: env.string('VITE_OLLAMA_HOST'),
      model: env.string('VITE_OLLAMA_MODEL'),
      numCtx: env.number('VITE_OLLAMA_NUM_CTX'),
      timeoutMs: env.number('VITE_OLLAMA_TIMEOUT_MS'),
      retries: env.number('VITE_OLLAMA_RETRIES'),
    },
    bridge: {
      host: env.string('VITE_BRIDGE_HOST'),
      timeoutMs: env.number('VITE_BRIDGE_TIMEOUT_MS'),
    },
    aiServer: {
      host: env.optionalString('VITE_AI_SERVER_HOST', 'http://127.0.0.1:8001'),
      token: env.optionalString('VITE_AI_SERVER_TOKEN'),
      timeoutMs: env.number('VITE_PROBE_TIMEOUT_MS') * 3,
      chatTimeoutMs: env.number('VITE_BRIDGE_TIMEOUT_MS'),
    },
    analysis: {
      dailyEscalationLimit: env.number('VITE_ESCALATION_DAILY_LIMIT'),
      minConfidence: env.number('VITE_ESCALATION_MIN_CONFIDENCE'),
      probeTimeoutMs: env.number('VITE_PROBE_TIMEOUT_MS'),
    },
    rosbridge: loadRosbridge(env, unityEnabled || robotCameraEnabled),
    unityVideo,
    unityCamera: loadUnityCamera(env, unityEnabled),
    limoCamera: { ...robotVideo, topic: env.string('VITE_LIMO_CAMERA_TOPIC') },
    webcamCamera: {
      ...robotVideo,
      topic: env.optionalString('VITE_WEBCAM_CAMERA_TOPIC', '/kitting/webcam/compressed'),
      // 웹캠은 초당 15장 안팎으로 옵니다. 그보다 좁은 간격이면 모두 받습니다.
      throttleMs: env.optionalNumber('VITE_WEBCAM_CAMERA_THROTTLE_MS', 50),
    },
    fr5Camera: {
      ...robotVideo,
      topic: env.string('VITE_FR5_CAMERA_TOPIC'),
      // 실물 영상은 1920x1080 이라 제한 없이 받으면 데이터가 너무 많습니다.
      throttleMs: env.optionalNumber('VITE_FR5_CAMERA_THROTTLE_MS', 200),
    },
  };
}

/** 이미 쓰던 .env 가 그대로 동작하도록 모두 기본값을 둡니다. */
function loadProcess(env: EnvReader): ProcessConfig {
  return {
    stateTopic: env.optionalString('VITE_STATE_EVENT_TOPIC', '/state_event'),
    commandTopic: env.optionalString('VITE_OPERATOR_COMMAND_TOPIC', '/operator_command'),
    cardTopic: env.optionalString('VITE_CARD_ORDER_TOPIC', '/perception/card_order'),
    odometryTopic: env.optionalString('VITE_ODOMETRY_TOPIC', '/odometry/filtered'),
    jointStatesTopic: env.optionalString('VITE_FR5_JOINT_STATES_TOPIC', '/fr5/joint_states'),
    twinTopic: env.optionalString('VITE_TWIN_METRICS_TOPIC', '/twin/metrics'),
    // camera_info 를 세면 영상이 끊겨도 정상으로 보여서, 실제로 받는 영상을 셉니다.
    cameraFrameTopic: env.string('VITE_FR5_CAMERA_TOPIC'),
    lineErrorTopic: env.optionalString('VITE_LINE_ERROR_TOPIC', '/line_error'),
    cameraHealthTopic: env.optionalString('VITE_CAMERA_HEALTH_TOPIC', '/health/camera_server'),
    packingReportTopic: env.optionalString('VITE_PACKING_REPORT_TOPIC', '/packing/report'),
    commandTimeoutMs: env.optionalNumber('VITE_COMMAND_TIMEOUT_MS', 5000),
    requestTimeoutMs: env.optionalNumber('VITE_MAIN_SERVER_TIMEOUT_MS', 3000),
    mainServerPath: '/main-server',
  };
}

/** 이미 쓰던 .env 가 그대로 동작하도록 모두 기본값을 둡니다. */
function loadVoice(env: EnvReader): VoiceConfig {
  return {
    refreshMs: env.optionalNumber('VITE_VOICE_REFRESH_MS', 2000),
    confirmSeconds: env.optionalNumber('VITE_VOICE_CONFIRM_SECONDS', 8),
    maxChars: env.optionalNumber('VITE_VOICE_MAX_CHARS', 200),
    activity: {
      minLevel: env.optionalNumber('VITE_VOICE_MIN_LEVEL', 0.015),
      noiseRatio: env.optionalNumber('VITE_VOICE_NOISE_RATIO', 3),
      minSpeechMs: env.optionalNumber('VITE_VOICE_MIN_SPEECH_MS', 200),
      silenceMs: env.optionalNumber('VITE_VOICE_SILENCE_MS', 900),
      maxMs: env.optionalNumber('VITE_VOICE_MAX_SECONDS', 8) * 1000,
    },
    requireName: env.optionalBoolean('VITE_VOICE_REQUIRE_NAME', true),
    nameAliases: env.optionalList('VITE_VOICE_NAME_ALIASES', []),
    followUpSeconds: env.optionalNumber('VITE_VOICE_FOLLOWUP_SECONDS', 8),
    followUpAfterReply: env.optionalBoolean('VITE_VOICE_FOLLOWUP_AFTER_REPLY', true),
    historyTurns: env.optionalNumber('VITE_VOICE_HISTORY_TURNS', 6),
    analysis: {
      pollSeconds: env.optionalNumber('VITE_VOICE_ANALYSIS_POLL_SECONDS', 5),
      timeoutSeconds: env.optionalNumber('VITE_VOICE_ANALYSIS_TIMEOUT_SECONDS', 300),
    },
    idleStopSeconds: env.optionalNumber('VITE_VOICE_IDLE_STOP_SECONDS', 120),
    speech: {
      enabled: env.optionalBoolean('VITE_VOICE_SPEAK', true),
      engine: env.optionalString('VITE_VOICE_SPEAK_ENGINE', 'server') === 'browser' ? 'browser' : 'server',
      lang: env.optionalString('VITE_VOICE_SPEAK_LANG', 'ko-KR'),
      voiceName: env.optionalString('VITE_VOICE_SPEAK_VOICE'),
      rate: env.optionalNumber('VITE_VOICE_SPEAK_RATE', 1),
      tailMs: env.optionalNumber('VITE_VOICE_UNMUTE_DELAY_MS', 400),
    },
    control: {
      enabled: env.optionalBoolean('VITE_VOICE_CONTROL', true),
      estop: env.optionalList('VITE_VOICE_ESTOP_WORDS', ['비상정지', '긴급정지', '비상스톱']),
      stopNow: env.optionalList('VITE_VOICE_STOP_NOW_WORDS', ['멈춰', '멈춰줘', '스톱']),
      notCommand: env.optionalList('VITE_VOICE_NOT_COMMAND_WORDS', ['풀', '해제', '리셋', '왜', '언제', '어떻게', '버튼']),
      pause: env.optionalList('VITE_VOICE_PAUSE_WORDS', ['정지', '정지해', '정지해줘', '일시정지', '일시정지해줘', '잠깐멈춰']),
      start: env.optionalList('VITE_VOICE_START_WORDS', ['시작', '시작해', '시작해줘', '작업시작']),
      resume: env.optionalList('VITE_VOICE_RESUME_WORDS', ['재개', '재개해', '재개해줘', '다시시작', '다시시작해', '다시움직여']),
    },
    bargeIn: env.optionalBoolean('VITE_VOICE_BARGE_IN', true),
    hush: env.optionalList('VITE_VOICE_HUSH_WORDS', ['그만', '그만해', '그만해줘', '그만말해', '조용', '조용히해', '됐어']),
    stopNeedsName: env.optionalBoolean('VITE_VOICE_STOP_NEEDS_NAME', false),
    motionNeedsName: env.optionalBoolean('VITE_VOICE_MOTION_NEEDS_NAME', true),
    yes: env.optionalList('VITE_VOICE_YES_WORDS', ['네', '예', '응']),
    no: env.optionalList('VITE_VOICE_NO_WORDS', ['아니', '아니요', '취소']),
  };
}

function loadRosbridge(env: EnvReader, enabled: boolean): RosbridgeConfig {
  return {
    enabled,
    // 꺼져 있으면 주소가 비어 있어도 됩니다.
    url: enabled ? env.string('VITE_ROSBRIDGE_URL') : '',
    reconnectMs: env.number('VITE_UNITY_RECONNECT_MS'),
  };
}

function loadVideo(env: EnvReader, enabled: boolean): VideoConfig {
  return {
    enabled,
    topic: env.string('VITE_UNITY_VIDEO_TOPIC'),
    type: env.string('VITE_UNITY_VIDEO_TYPE'),
    throttleMs: env.number('VITE_UNITY_VIDEO_THROTTLE_MS'),
    staleMs: env.number('VITE_UNITY_VIDEO_STALE_MS'),
  };
}

function loadUnityCamera(env: EnvReader, enabled: boolean): UnityCameraConfig {
  return {
    enabled,
    topic: env.string('VITE_UNITY_CAMERA_CMD_TOPIC'),
    type: env.string('VITE_UNITY_CAMERA_CMD_TYPE'),
    intervalMs: env.number('VITE_UNITY_CAMERA_INTERVAL_MS'),
    degPerPixel: env.number('VITE_UNITY_CAMERA_DEG_PER_PIXEL'),
    panMPerPixel: env.number('VITE_UNITY_CAMERA_PAN_M_PER_PIXEL'),
    zoomStep: env.number('VITE_UNITY_CAMERA_ZOOM_STEP'),
    pitchMinDeg: env.number('VITE_UNITY_CAMERA_PITCH_MIN_DEG'),
    pitchMaxDeg: env.number('VITE_UNITY_CAMERA_PITCH_MAX_DEG'),
    zoomLimit: env.number('VITE_UNITY_CAMERA_ZOOM_LIMIT'),
    panLimitM: env.number('VITE_UNITY_CAMERA_PAN_LIMIT_M'),
  };
}
