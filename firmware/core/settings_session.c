#include "settings_session.h"
bool os_settings_boot(os_settings_session *session,os_run *r,const os_board_io *board,const os_settings_io *store,const os_settings *fallback,const os_offsets *offsets,bool hardware_validated){
    os_settings s;unsigned slot;uint32_t generation=0;
    *session=(os_settings_session){0};
    bool loaded=os_settings_load(store,&s,&generation,&slot);
    if(!loaded)s=*fallback;
    if(!os_settings_valid(&s)||!os_run_init(r,board,&s.drive,offsets))return false;
    os_controller *c=&r->drive.control;
    c->cfg=s.protection;c->pid_cfg=s.pid;c->motion_cfg=s.motion;c->limits=s.limits;c->mode=(os_mode)s.mode;
    c->hal_validated=hardware_validated&&loaded;
    session->generation=generation;session->loaded=loaded;session->enable_high=s.enable_high;
    if(s.enable_high==OS_EN_HOLD)r->software_hold=true;
    /* Only a previously saved, hardware-qualified physical-EN configuration
     * is eligible for one guarded boot hold. The run owner checks LUT/ADC,
     * faults, mode, limits, stationarity and effective EN before gating. */
    r->boot_hold_pending=c->hal_validated&&!r->software_hold;
    session->calibration_state=s.calibration_state;session->calibration_crc=s.calibration_crc;
    return true;
}
bool os_settings_commit(os_settings_session *session,os_run *r,const os_settings_io *store,bool quiesced){
    os_controller *c=&r->drive.control;
    r->boot_hold_pending=false;
    if(!quiesced||r->gate.enabled||r->enable||r->teaching||!os_setup_allowed(c)||r->drive.pending_fault)return false;
    os_settings s={c->cfg,c->pid_cfg,c->motion_cfg,c->limits,r->drive.cfg,session->enable_high,session->calibration_state,session->calibration_crc,(uint8_t)c->mode};
    if(!os_settings_valid(&s))return false;
    /* No encoder observations during flash programming: do not assume shaft stayed still. */
    r->reference_confirmed=false;c->latest.reference_valid=false;c->position_lost=true;
    c->healthy_ms=0;r->adc_good=false;r->tick_seen=false;r->drive.phase_valid=false;
    os_encoder_reset(&r->drive.encoder);
    if(!os_settings_save(store,&s))return false;
    unsigned slot;uint32_t generation;
    if(!os_settings_load(store,&s,&generation,&slot))return false;
    session->generation=generation;session->loaded=true;
    return true;
}
size_t os_storage_dispatch(os_settings_session *session,os_run *r,const os_settings_io *store,bool quiesced,const uint8_t *in,size_t n,uint8_t *out){
    if(!os_frame_valid(in,n))return 0;
    uint8_t len=1u;out[6]=OS_OK;
    if(in[4]==OS_SET_DRIVE){
        if(in[5]!=15u||in[17]>1u||in[20]>OS_EN_HOLD)out[6]=OS_BAD_LENGTH;
        else{
            os_drive_config d={os_wire_get16(in+6),os_wire_get16(in+8),os_wire_get16(in+10),os_wire_get16(in+12),os_wire_get16(in+14),in[16],in[17]!=0u,os_wire_get16(in+18)};
            os_controller *c=&r->drive.control;
            os_settings s={c->cfg,c->pid_cfg,c->motion_cfg,c->limits,d,in[20],session->calibration_state,session->calibration_crc,(uint8_t)c->mode};
            if(r->gate.enabled||r->enable||r->teaching||!os_setup_allowed(c)||r->drive.pending_fault||!os_settings_valid(&s))out[6]=OS_REJECTED;
            else{
                /* Geometry and polarity changes require a new commissioning pass. */
                r->boot_hold_pending=false;
                if(d.geometry!=r->drive.cfg.geometry){
                    /* Electrical alignment depends on the motor pole count. */
                    session->calibration_state=OS_CAL_DIRTY;session->calibration_crc=0;
                }
                r->drive.cfg=d;session->enable_high=s.enable_high;
                if(s.enable_high==OS_EN_HOLD)r->software_hold=true;
                c->hal_validated=false;c->healthy_ms=0;r->adc_good=false;
                r->reference_confirmed=false;c->latest.reference_valid=false;c->position_lost=true;
                r->drive.remainder=0;r->drive.fast_phase_valid=false;
            }
        }
    }else if(in[5])out[6]=OS_BAD_LENGTH;
    else if(in[4]==OS_GET_DRIVE){
        const os_drive_config *d=&r->drive.cfg;uint8_t *p=out+7;
        os_wire_put16(p,d->microsteps);os_wire_put16(p+2,d->max_encoder_delta);os_wire_put16(p+4,d->phase_limit);os_wire_put16(p+6,d->current_gain_q11);os_wire_put16(p+8,d->compare_limit);
        p[10]=d->geometry;p[11]=(uint8_t)d->reverse;os_wire_put16(p+12,d->trip_limit);p[14]=session->enable_high;len=16;
    }else if(in[4]==OS_GET_STORAGE){
        out[7]=(uint8_t)session->loaded;out[8]=session->enable_high;
        for(unsigned i=0;i<4;i++)out[9+i]=(uint8_t)(session->generation>>(i*8u));
        len=7;
    }else if(in[4]==OS_SAVE_SETTINGS){if(!os_settings_commit(session,r,store,quiesced))out[6]=OS_REJECTED;}
    else out[6]=OS_UNSUPPORTED;
    return os_frame_reply(in,out,len);
}
