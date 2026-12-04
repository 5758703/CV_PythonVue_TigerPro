from .auth import auth_bp
from .user import user_bp
from .role import role_bp
from .dept import dept_bp
from .job import job_bp
from .menu import menu_bp
from .organization import organization_bp
from .organization_type import organization_type_bp
from .ai_model import ai_model_bp
from .camera import camera_bp
from .water_level import water_level_bp
from .training import training_bp
from .badminton import badminton_bp
from .face import face_bp
from .reid import reid_bp
from .alert import alert_bp
from .table_recog import table_recog_bp
from .vehicle import vehicle_bp
from .absence import absence_bp
from .handpose import handpose_bp
from .fall import fall_bp
from .openapi_v1 import openapi_v1_bp
from .open_app_admin import open_app_bp
from .portal import portal_bp
from .mtmc import mtmc_bp
from .defect import defect_bp
from .pipeline import pipeline_bp
from .model_scenario import model_scenario_bp
from .squat import squat_bp
from .radar import radar_bp
from .offshore_fire import offshore_fire_bp
from .moss_live import moss_live_bp

all_blueprints = [auth_bp, user_bp, role_bp, dept_bp, job_bp, menu_bp, organization_bp, organization_type_bp, ai_model_bp,
                  camera_bp, water_level_bp, training_bp, badminton_bp, face_bp, reid_bp, alert_bp,
                  table_recog_bp, vehicle_bp, absence_bp, handpose_bp, fall_bp, openapi_v1_bp, open_app_bp,
                  portal_bp, mtmc_bp, defect_bp, pipeline_bp]
all_blueprints.append(model_scenario_bp)
all_blueprints.append(squat_bp)
all_blueprints.append(radar_bp)
all_blueprints.append(offshore_fire_bp)
all_blueprints.append(moss_live_bp)

__all__ = ["all_blueprints", "auth_bp", "user_bp", "role_bp", "dept_bp", "job_bp", "menu_bp",
           "ai_model_bp", "camera_bp", "water_level_bp", "training_bp", "badminton_bp", "face_bp",
           "reid_bp", "alert_bp", "table_recog_bp", "vehicle_bp", "absence_bp", "handpose_bp",
           "fall_bp", "openapi_v1_bp", "open_app_bp", "portal_bp", "mtmc_bp", "defect_bp", "pipeline_bp"]
__all__.append("model_scenario_bp")
__all__.append("squat_bp")
__all__.append("radar_bp")
__all__.append("offshore_fire_bp")
__all__.append("moss_live_bp")
