from fastapi import APIRouter, Depends
from app.api import deps
from app.api.v1.endpoints import subjects, knowledge_points, tags, tag_categories, questions, upload, login, users, system_settings, ai_config, chat, tools, activity_logs, import_tasks, prompts, setup, system, subject_prompts, subject_answer_space, compositions, paper_imports, stimuli, media, dashboard, api_keys, teams, backups, assessments, homework, submissions, capture_batches

api_router = APIRouter()
api_router.include_router(setup.router, prefix="/setup", tags=["setup"])
api_router.include_router(system.router, prefix="/system", tags=["system"])
api_router.include_router(backups.router, prefix="/backups", tags=["backups"])
api_router.include_router(login.router, tags=["login"])
api_router.include_router(users.router, prefix="/users", tags=["users"])
api_router.include_router(teams.router, prefix="/teams", tags=["teams"])
api_router.include_router(subjects.router, prefix="/subjects", tags=["subjects"])
api_router.include_router(subject_prompts.router, prefix="/subjects", tags=["subject-prompts"])
api_router.include_router(subject_answer_space.router, prefix="/subjects", tags=["subject-answer-space"])
api_router.include_router(stimuli.router, prefix="/subjects", tags=["stimuli"])
api_router.include_router(media.subject_router, prefix="/subjects", tags=["media"])
api_router.include_router(media.router, prefix="/media", tags=["media"])
api_router.include_router(compositions.router, prefix="/compositions", tags=["compositions"])
api_router.include_router(compositions.folders_router, prefix="/folders", tags=["folders"])
api_router.include_router(paper_imports.router, prefix="/subjects", tags=["paper-imports"])
api_router.include_router(assessments.router, tags=["assessments"])
api_router.include_router(homework.router, tags=["homework"])
api_router.include_router(submissions.router, tags=["submissions"])
api_router.include_router(capture_batches.router, tags=["capture-batches"])
api_router.include_router(knowledge_points.router, prefix="/knowledge-points", tags=["knowledge-points"])
api_router.include_router(tags.router, prefix="/tags", tags=["tags"])
api_router.include_router(tag_categories.router, prefix="/tag-categories", tags=["tag-categories"])
api_router.include_router(questions.router, prefix="/questions", tags=["questions"])
api_router.include_router(
    upload.router,
    prefix="/upload",
    tags=["upload"],
    dependencies=[Depends(deps.get_current_active_user)],
)
api_router.include_router(import_tasks.router, prefix="/imports", tags=["imports"])
api_router.include_router(system_settings.router, prefix="/settings", tags=["settings"])
api_router.include_router(ai_config.router, prefix="/ai-config", tags=["ai-config"])
api_router.include_router(chat.router, prefix="/chat", tags=["chat"])
api_router.include_router(prompts.router, prefix="/chat/prompts", tags=["prompts"])
api_router.include_router(tools.router, prefix="/tools", tags=["tools"])
api_router.include_router(dashboard.router, prefix="/dashboard", tags=["dashboard"])
api_router.include_router(activity_logs.router, prefix="/activity-logs", tags=["activity-logs"])
api_router.include_router(api_keys.router, prefix="/api-keys", tags=["api-keys"])


