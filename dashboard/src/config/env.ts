/**
 * 환경변수(.env 의 VITE_*)를 읽어 타입이 있는 설정 객체로 바꿉니다.
 * 값이 없거나 형식이 틀리면 시작할 때 바로 알 수 있도록 예외를 던집니다.
 */
type RawEnv = Readonly<Record<string, string | undefined>>;

export class EnvReader {
  constructor(private readonly source: RawEnv) {}

  string(key: string): string {
    const value = this.source[key]?.trim();
    if (!value) throw new Error(`환경변수 ${key} 가 설정되지 않았습니다. .env.example 을 참고하세요.`);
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
  readonly demoMode: boolean;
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
  /** FR5 카메라의 초당 장수를 세는 토픽 (sensor_msgs/CameraInfo) */
  readonly cameraInfoTopic: string;
  /** LIMO 라인 위치 (limo_msgs/LineError) */
  readonly lineErrorTopic: string;
  /** 인식 카메라 서버의 상태 (glr_interfaces/Health) */
  readonly cameraHealthTopic: string;
  /** 명령을 보낸 뒤 이 시간(ms) 안에 확인 사건이 없으면 응답 없음 */
  readonly commandTimeoutMs: number;
  readonly requestTimeoutMs: number;
  /** 메인 서버로 가는 프록시 경로 (vite.config.ts) */
  readonly mainServerPath: string;
}

export interface AppConfig {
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
}

export function loadConfig(env: EnvReader = new EnvReader(import.meta.env)): AppConfig {
  const unityEnabled = env.boolean('VITE_UNITY_LINK_ENABLED');
  // 비워 두면 예전처럼 Unity 연동 값을 따릅니다.
  const robotCameraEnabled = env.optionalBoolean('VITE_ROBOT_CAMERA_ENABLED', unityEnabled);
  const unityVideo = loadVideo(env, unityEnabled);
  const robotVideo = { ...unityVideo, enabled: robotCameraEnabled };
  return {
    process: loadProcess(env),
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
      demoMode: env.boolean('VITE_DEMO_MODE'),
      dailyEscalationLimit: env.number('VITE_ESCALATION_DAILY_LIMIT'),
      minConfidence: env.number('VITE_ESCALATION_MIN_CONFIDENCE'),
      probeTimeoutMs: env.number('VITE_PROBE_TIMEOUT_MS'),
    },
    rosbridge: loadRosbridge(env, unityEnabled || robotCameraEnabled),
    unityVideo,
    unityCamera: loadUnityCamera(env, unityEnabled),
    limoCamera: { ...robotVideo, topic: env.string('VITE_LIMO_CAMERA_TOPIC') },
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
    cameraInfoTopic: env.optionalString('VITE_FR5_CAMERA_INFO_TOPIC', '/fr5/real/camera/camera_info'),
    lineErrorTopic: env.optionalString('VITE_LINE_ERROR_TOPIC', '/line_error'),
    cameraHealthTopic: env.optionalString('VITE_CAMERA_HEALTH_TOPIC', '/health/camera_server'),
    commandTimeoutMs: env.optionalNumber('VITE_COMMAND_TIMEOUT_MS', 5000),
    requestTimeoutMs: env.optionalNumber('VITE_MAIN_SERVER_TIMEOUT_MS', 3000),
    mainServerPath: '/main-server',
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
