#define _POSIX_C_SOURCE 200809L
#include <jack/jack.h>
#include <math.h>
#include <stdatomic.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/socket.h>
#include <netinet/in.h>
#include <unistd.h>
#include <time.h>

enum { INSERT=0, SEND_THRU=1, PARALLEL_MIX=2 };
typedef struct { jack_port_t *in,*send,*ret,*out; int mode; float mix; int invert; } loop_t;
static loop_t loops[2];
static atomic_int stopped=0;
static int control_fd=-1;
static int process(jack_nframes_t n, void *arg) {
  (void)arg;
  char msg[256];
  ssize_t got;
  while ((got=recv(control_fd,msg,sizeof(msg)-1,MSG_DONTWAIT))>0) {
    msg[got]='\0'; char *save=NULL;
    for (char *line=strtok_r(msg,"\n",&save); line; line=strtok_r(NULL,"\n",&save)) {
      unsigned ix,inv; float mix; char mode[24];
      if (sscanf(line,"%u %23s %f %u",&ix,mode,&mix,&inv)!=4 || ix<1 || ix>2) continue;
      loops[ix-1].mode=!strcmp(mode,"send_thru")?SEND_THRU:!strcmp(mode,"parallel_mix")?PARALLEL_MIX:INSERT;
      loops[ix-1].mix=fminf(1.f,fmaxf(0.f,mix)); loops[ix-1].invert=inv?1:0;
    }
  }
  for (unsigned i=0;i<2;i++) {
    float *in=jack_port_get_buffer(loops[i].in,n), *send=jack_port_get_buffer(loops[i].send,n);
    float *ret=jack_port_get_buffer(loops[i].ret,n), *out=jack_port_get_buffer(loops[i].out,n);
    int mode=loops[i].mode; float mix=loops[i].mix, sign=loops[i].invert?-1.f:1.f;
    memcpy(send,in,n*sizeof(float));
    if (mode==INSERT) for (jack_nframes_t f=0;f<n;f++) out[f]=sign*ret[f];
    else if (mode==SEND_THRU) memcpy(out,in,n*sizeof(float));
    else for (jack_nframes_t f=0;f<n;f++) out[f]=(1.f-mix)*in[f]+sign*mix*ret[f];
  }
  return 0;
}
static void shutdown_cb(void *arg) { (void)arg; atomic_store(&stopped,1); }
static jack_port_t *reg(jack_client_t *c,const char *name,unsigned flags) {
  return jack_port_register(c,name,JACK_DEFAULT_AUDIO_TYPE,flags,0);
}
static void nap(void) { struct timespec t={.tv_sec=0,.tv_nsec=250000000}; nanosleep(&t,NULL); }
int main(void) {
  int fd=socket(AF_INET,SOCK_DGRAM|SOCK_NONBLOCK,0); if(fd<0){perror("socket");return 1;}
  struct sockaddr_in addr={.sin_family=AF_INET,.sin_port=htons(38865),.sin_addr.s_addr=htonl(INADDR_LOOPBACK)};
  if(bind(fd,(struct sockaddr*)&addr,sizeof(addr))<0){perror("bind");return 1;} control_fd=fd;
  for(;;) {
    atomic_store(&stopped,0); jack_status_t status=0;
    jack_client_t *c=jack_client_open("AIFPBLoopDSP",JackNoStartServer,&status);
    if(!c){nap();continue;}
    int ok=1;
    for(unsigned i=0;i<2;i++) {
      char name[40];
      snprintf(name,sizeof(name),"loop%u_in",i+1); loops[i].in=reg(c,name,JackPortIsInput);
      snprintf(name,sizeof(name),"loop%u_send",i+1); loops[i].send=reg(c,name,JackPortIsOutput);
      snprintf(name,sizeof(name),"loop%u_return",i+1); loops[i].ret=reg(c,name,JackPortIsInput);
      snprintf(name,sizeof(name),"loop%u_out",i+1); loops[i].out=reg(c,name,JackPortIsOutput);
      loops[i].mode=INSERT; loops[i].mix=.5f; loops[i].invert=0;
      if(!loops[i].in||!loops[i].send||!loops[i].ret||!loops[i].out)ok=0;
    }
    if(!ok||jack_set_process_callback(c,process,NULL)) {
      jack_client_close(c); nap(); continue;
    }
    jack_on_shutdown(c,shutdown_cb,NULL);
    if(jack_activate(c)) { jack_client_close(c); nap(); continue; }
    while(!atomic_load(&stopped)) nap();
    jack_client_close(c); nap();
  }
}
