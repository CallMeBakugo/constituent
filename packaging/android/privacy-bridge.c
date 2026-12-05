#include <jni.h>
#include <stdint.h>
#include <stdatomic.h>

static JavaVM *vm;
static jclass privacy;
static jmethodID request;
static _Atomic(void (*)(void)) notify;
static atomic_uint epoch;

JNIEXPORT jint JNI_OnLoad(JavaVM *machine, void *reserved) {
    JNIEnv *env;
    vm = machine;
    if ((*machine)->GetEnv(machine,(void **)&env,JNI_VERSION_1_6) != JNI_OK) return JNI_ERR;
    jclass cls = (*env)->FindClass(env, "org/constituent/mobile/Privacy");
    if (!cls) return JNI_ERR;
    privacy = (*env)->NewGlobalRef(env, cls);
    request = (*env)->GetStaticMethodID(env, privacy, "request", "(Ljava/lang/String;[B)[B");
    return request ? JNI_VERSION_1_6 : JNI_ERR;
}
JNIEXPORT void JNICALL Java_org_constituent_mobile_Privacy_screenOff(JNIEnv *env,jclass cls) {
    atomic_fetch_add(&epoch, 1);
    void (*callback)(void) = atomic_load(&notify);
    if (callback) callback();
}
unsigned lock_epoch(void) { return atomic_load(&epoch); }
void lock_callback(void (*cb)(void)) { atomic_store(&notify, cb); }

int app_request(const char *name, const uint8_t *data, int n, uint8_t *out, int cap) {
    JNIEnv *env;
    if (!vm) return -1;
    int attached = (*vm)->GetEnv(vm,(void **)&env,JNI_VERSION_1_6) == JNI_EDETACHED;
    if (attached && (*vm)->AttachCurrentThread(vm,&env,0) != JNI_OK) return -1;
    int size = -1;
    if ((*env)->PushLocalFrame(env, 8) != 0) goto done;
    jstring op = (*env)->NewStringUTF(env, name);
    jbyteArray in = (*env)->NewByteArray(env, n);
    if (!op || !in) goto endframe;
    (*env)->SetByteArrayRegion(env, in, 0,n,(const jbyte *)data);
    jbyteArray res = (*env)->CallStaticObjectMethod(env,privacy,request,op,in);
    if (!(*env)->ExceptionCheck(env) && res) {
        int len = (*env)->GetArrayLength(env,res);
        if (len <= cap) { (*env)->GetByteArrayRegion(env,res,0,len,(jbyte *)out); size=len; }
    }
endframe:
    (*env)->PopLocalFrame(env,0);
done:
    if ((*env)->ExceptionCheck(env)) { (*env)->ExceptionClear(env); size=-1; }
    if (attached) (*vm)->DetachCurrentThread(vm);
    return size;
}
