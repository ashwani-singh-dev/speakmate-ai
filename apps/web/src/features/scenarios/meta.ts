import { Briefcase, Coffee, Handshake, Languages, Scale, UserCheck, type LucideIcon } from "lucide-react";

export type CategoryId = "everyday" | "workplace" | "interviews" | "freelancing" | "english" | "difficult";

export const CATEGORY_META: Record<CategoryId, { label: string; icon: LucideIcon; tone: string }> = {
  everyday: { label: "Everyday life", icon: Coffee, tone: "bg-warning-soft text-warning" },
  workplace: { label: "Workplace", icon: Briefcase, tone: "bg-info-soft text-info" },
  interviews: { label: "Interviews", icon: UserCheck, tone: "bg-partner-soft text-partner" },
  freelancing: { label: "Freelancing", icon: Handshake, tone: "bg-success-soft text-success" },
  english: { label: "English practice", icon: Languages, tone: "bg-user-soft text-user" },
  difficult: { label: "Difficult conversations", icon: Scale, tone: "bg-danger-soft text-danger" },
};

export function categoryMeta(id: string) {
  return CATEGORY_META[id as CategoryId] ?? CATEGORY_META.everyday;
}

export const DIFFICULTY_META: Record<string, { label: string; level: number }> = {
  beginner: { label: "Beginner", level: 1 },
  intermediate: { label: "Intermediate", level: 2 },
  advanced: { label: "Advanced", level: 3 },
};
