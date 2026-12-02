// Frontend TypeScript contract matching backend Pydantic models

export type SpeakerRole = 'caller' | 'dispatcher' | 'system';
export type UrgencyLevel = 'RED' | 'YELLOW' | 'GREEN';
export type StressZone = 'GREEN' | 'YELLOW' | 'RED';
export type DispatcherStatus = 'available' | 'active_call' | 'post_call_doc' | 'on_rest' | 'alert_triggered';

export interface DialogueTurn {
  id: string;
  speaker: SpeakerRole;
  text: string;
  timestamp: number;
  confidence?: number;
  wpm?: number;
  pitch_hz?: number;
}

export interface TriageFact {
  key: string;
  label: string;
  value: string;
  confidence: number;
  source_quote?: string;
  verified: boolean;
}

export interface ChecklistItem {
  id: string;
  text: string;
  checked: boolean;
  extracted_answer?: string;
  mandatory_for_level?: UrgencyLevel;
}

export interface TriageAssessment {
  level: UrgencyLevel;
  color: 'red' | 'yellow' | 'green';
  title: string;
  protocol_code: string;
  target_arrival_minutes: number;
  xai_reason: string;
  recommended_brigade: string;
  differential_diagnosis: string[];
}

export interface CallCard {
  call_id: string;
  caller_phone: string;
  start_time: string;
  patient_name?: string;
  patient_age?: string;
  patient_gender?: string;
  address?: string;
  intercom_code?: string;
  entrance?: string;
  floor?: string;
  apartment?: string;
  chief_complaint: string;
  anamnesis_notes: string;
  facts: TriageFact[];
  checklist: ChecklistItem[];
  next_questions: string[];
  triage: TriageAssessment;
}

export interface StressMetric {
  score: number;
  zone: StressZone;
  speech_rate_wpm: number;
  pitch_jitter_pct: number;
  cognitive_load_index: number;
  negative_markers_count: number;
  xai_explanation: string;
  breathing_guidance_active: boolean;
}

export interface DispatcherState {
  id: string;
  name: string;
  post: string;
  shift_hours: number;
  calls_completed: number;
  critical_calls_today: number;
  status: DispatcherStatus;
  current_call_id?: string;
  stress: StressMetric;
  alert_history: string[];
}

export interface ScenarioMeta {
  id: string;
  title: string;
  badge: string;
  expected_urgency: UrgencyLevel;
  description: string;
  steps_count: number;
}
