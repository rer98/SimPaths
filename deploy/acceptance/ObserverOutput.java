/* (C) Copyright 2026, by Ross Richardson
 * Test-only NIO destination to pause or fail an actual observer append on a local file.
 * @author ross richardson
 */
import java.io.*;
import java.lang.reflect.*;
import java.net.URI;
import java.nio.channels.*;
import java.nio.file.*;
import java.nio.file.attribute.*;
import java.nio.file.spi.FileSystemProvider;
import java.util.*;
import java.util.concurrent.*;
import java.util.concurrent.atomic.*;

final class ObserverOutput extends FileSystemProvider {
    final Path target;
    final CountDownLatch entered=new CountDownLatch(1);
    final CountDownLatch release=new CountDownLatch(1);
    final AtomicReference<Thread> writer=new AtomicReference<>();
    final boolean torn;

    ObserverOutput(Path target, boolean torn) {
        this.target=target;
        this.torn=torn;
    }

    Path instrumented() {
        var owner=this;
        FileSystem fs = new FileSystem() {
            public FileSystemProvider provider(){return owner;}
            public void close(){}
            public boolean isOpen(){return true;}
            public boolean isReadOnly(){return false;}
            public String getSeparator(){return "/";}
            public Iterable<Path> getRootDirectories(){throw new UnsupportedOperationException();}
            public Iterable<FileStore> getFileStores(){throw new UnsupportedOperationException();}
            public Set<String> supportedFileAttributeViews(){return Set.of("basic");}
            public Path getPath(String first,String...rest){throw new UnsupportedOperationException();}
            public PathMatcher getPathMatcher(String s){throw new UnsupportedOperationException();}
            public UserPrincipalLookupService getUserPrincipalLookupService(){throw new UnsupportedOperationException();}
            public WatchService newWatchService(){throw new UnsupportedOperationException();}
        };
        return (Path)Proxy.newProxyInstance(getClass().getClassLoader(), new Class<?>[]{Path.class}, (o,m,a)->{
            if (m.getName().equals("getFileSystem")) return fs;
            try {return m.invoke(target,a);} catch(InvocationTargetException e){throw e.getCause();}
        });
    }
    public OutputStream newOutputStream(Path path, OpenOption... options) throws IOException {
        Thread caller=Thread.currentThread();
        writer.compareAndSet(null,caller);
        if (writer.get()!=caller || !caller.getName().equals("performance-numeric-writer")) {
            System.err.println("UNEXPECTED WRITER "+caller);
            throw new IOException("Unexpected writer");
        }
        entered.countDown();
        // Simulate a filesystem which ignores interruption during an append.
        while (true) {
            try {
                release.await();
                break;
            } catch (InterruptedException ignored) {
                System.err.println("INTERRUPTED APPEND");
            }
        }
        if (torn) {
            try (var stream=Files.newOutputStream(target,options)) {
                stream.write('{');
            }
            throw new IOException("Injected write failure");
        }
        return Files.newOutputStream(target,options);
    }

    public SeekableByteChannel newByteChannel(Path path,Set<? extends OpenOption> opts,FileAttribute<?>... attrs) {
        throw new UnsupportedOperationException();
    }
    public String getScheme(){return "fixture";}
    public void checkAccess(Path p,AccessMode... modes)throws IOException {target.getFileSystem().provider().checkAccess(target,modes);}
    public <A extends BasicFileAttributes> A readAttributes(Path p,Class<A> type,LinkOption...opts)throws IOException{return Files.readAttributes(target,type,opts);}
    public <V extends FileAttributeView> V getFileAttributeView(Path p,Class<V> t,LinkOption...o){return Files.getFileAttributeView(target,t,o);}
    public Map<String,Object> readAttributes(Path p,String a,LinkOption...opts)throws IOException {return Files.readAttributes(target,a,opts);}
    public void setAttribute(Path p,String a,Object v,LinkOption...opts){throw new UnsupportedOperationException();}
    public FileSystem newFileSystem(URI uri,Map<String,?> env){throw new UnsupportedOperationException();}
    public FileSystem getFileSystem(URI uri){throw new UnsupportedOperationException();}
    public Path getPath(URI uri){throw new UnsupportedOperationException();}
    public DirectoryStream<Path> newDirectoryStream(Path p,DirectoryStream.Filter<? super Path> f){throw new UnsupportedOperationException();}
    public void createDirectory(Path p,FileAttribute<?>...a){throw new UnsupportedOperationException();}
    public void delete(Path p){throw new UnsupportedOperationException();}
    public void copy(Path p,Path q,CopyOption...o){throw new UnsupportedOperationException();}
    public void move(Path p,Path q,CopyOption...o){throw new UnsupportedOperationException();}
    public boolean isSameFile(Path p,Path q){throw new UnsupportedOperationException();}
    public boolean isHidden(Path p){throw new UnsupportedOperationException();}
    public FileStore getFileStore(Path p)throws IOException {return Files.getFileStore(target);}
}
