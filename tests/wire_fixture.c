/* Host-only pipe transport for protocol tests. Never enables a drive. */
#include "protocol.h"
#include "run_protocol.h"
#include "calibration_sweep.h"
#include "bringup.h"
#include "settings_session.h"
#include "calibration_check.h"
#include <stdio.h>
#include <string.h>
static int nibble(char ch){
    if(ch>='0'&&ch<='9')return ch-'0';
    if(ch>='a'&&ch<='f')return ch-'a'+10;
    if(ch>='A'&&ch<='F')return ch-'A'+10;
    return -1;
}
static uint8_t pages[2][OS_SETTINGS_PAGE];
static bool store_read(void *ctx,unsigned slot,uint8_t *out,unsigned n){(void)ctx;memcpy(out,pages[slot],n);return true;}
static bool store_erase(void *ctx,unsigned slot){(void)ctx;memset(pages[slot],255,OS_SETTINGS_PAGE);return true;}
static bool store_program(void *ctx,unsigned slot,unsigned off,uint16_t value){(void)ctx;pages[slot][off]&=(uint8_t)value;pages[slot][off+1]&=(uint8_t)(value>>8);return true;}
static uint32_t regs[6];
static const uint32_t addresses[]={0x40000c30u,0x40000d30u,0x40000c3cu,0x40000c40u,0x40000d3cu,0x40000d40u};
static uint32_t read_zero(void *ctx,uint32_t addr){if(ctx)for(unsigned i=0;i<6;i++)if(addresses[i]==addr)return regs[i];return 0;}
static void ignore_write(void *ctx,uint32_t addr,uint32_t value){if(ctx)for(unsigned i=0;i<6;i++)if(addresses[i]==addr)regs[i]=value;}
int main(int argc,char **argv){
    bool boot=argc==3&&!strcmp(argv[1],"--boot-image");
    bool studio=boot||(argc>1&&!strcmp(argv[1],"--studio"));
    memset(pages,255,sizeof pages);
    os_controller c;os_init(&c);
    os_board_io io={boot?regs:0,read_zero,ignore_write,0,0};os_run run;
    const os_drive_config cfg={16,1000,500,2048,300,25,false,600};
    const os_offsets offsets={2048,2048};
    if(argc>1&&!os_run_init(&run,&io,&cfg,&offsets))return 2;
    os_cal_sweep sweep={0};
    os_settings_session session={0};
    os_settings_io store={0,store_read,store_erase,store_program}; /* RAM-only flash emulator */
    uint32_t tick=0;uint16_t angle=0;bool valid_angle=false;
    if(boot){
        FILE *image=fopen(argv[2],"rb");if(!image)return 3;
        static uint16_t lut[16384];
        if(fseek(image,OS_SETTINGS_SLOT0,SEEK_SET)||fread(pages,1,sizeof pages,image)!=sizeof pages||
           fseek(image,0x8000,SEEK_SET)||fread(lut,1,sizeof lut,image)!=sizeof lut||fgetc(image)!=EOF){fclose(image);return 4;}
        fclose(image);
        os_settings fallback={c.cfg,c.pid_cfg,c.motion_cfg,c.limits,cfg,OS_EN_HOLD,0,0,OS_STEP_DIR};
        if(!os_settings_boot(&session,&run,&io,&store,&fallback,&offsets,true)||!session.loaded)return 5;
        os_calibration_check cal=os_check_managed_calibration(lut,session.calibration_state,session.calibration_crc,0,0);
        valid_angle=cal.flags==(OS_CAL_MARKERS|OS_CAL_WINDING);
        if(!valid_angle||run.gate.enabled||!run.software_hold)return 6;
        angle=lut[8840];
    }
    char line[OS_FRAME_MAX*2+4];uint8_t in[OS_FRAME_MAX],out[OS_FRAME_MAX];
    while(fgets(line,sizeof line,stdin)){
        size_t n=strcspn(line,"\r\n");
        if(n>sizeof(in)*2 || n%2){puts("-");fflush(stdout);continue;}
        bool valid=true;
        for(size_t i=0;i<n/2;i++){
            int a=nibble(line[2*i]),b=nibble(line[2*i+1]);
            if(a<0||b<0){valid=false;break;}
            in[i]=(uint8_t)(a*16+b);
        }
        size_t len=0;
        if(boot)for(unsigned i=0;i<120;i++){
            bool en=!run.software_hold;
            os_run_adc(&run,&io,en,valid_angle,angle,true,1321,2048,2048);
            os_run_tick(&run,&io,++tick,angle,valid_angle,0,en,false,false);
        }
        if(valid){
            if(studio&&n==16&&in[4]==OS_HELLO&&os_frame_valid(in,n/2)){
                out[6]=OS_OK;out[7]=0;out[8]=1;out[9]=13;out[10]=0;len=os_frame_reply(in,out,5);
            }
            else if(argc>1&&n>=16&&in[4]==OS_CAL_READINESS)len=os_cal_dispatch(&sweep,&run,&io,0,false,0,in,n/2,out);
            else if(argc>1&&n>=16&&in[4]==OS_GET_BENCH){os_bench b={0};len=os_bench_dispatch(&run.drive.control,&b,in,n/2,out);}
            else if(argc>1&&n>=16&&(in[4]==OS_GET_DRIVE||in[4]==OS_SET_DRIVE||in[4]==OS_GET_STORAGE||in[4]==OS_SAVE_SETTINGS))len=os_storage_dispatch(&session,&run,&store,studio,in,n/2,out);
            else len=argc>1?os_run_dispatch(&run,&io,in,n/2,out):os_dispatch(&c,in,n/2,out);
        }
        if(!len)puts("-");
        else{for(size_t i=0;i<len;i++)printf("%02x",(unsigned)out[i]);putchar('\n');}
        fflush(stdout);
    }
    return 0;
}
